// -*- c-basic-offset: 4; indent-tabs-mode: nil -*-
//
// An exact port of htsim's built-in NSCC (`-sender_cc_algo nscc`:
// UecSrc::updateCwndOnAck_NSCC, updateCwndOnNack_NSCC and the functions they
// call in uec.cpp). With `-pcm nscc_legacy.yaml -pcm_units native` a run sends
// exactly like the built-in version; datacenter/pcm_exact_match.sh and
// datacenter/pcm_vs_builtin.py check this. It exists to measure what PCM
// costs relative to code inside the transport (docs/pcm-results.md §5): with
// it, one PCM limit at a time (spec units, handler time) can be compared with
// the built-in NSCC. For the PCM NSCC of the evaluation, see nscc.cpp.
//
// The arithmetic copies uec.cpp expression for expression, with the same
// integer types, because the built-in version truncates in many places. The
// comments name the function each part comes from.
//
// It is for sender-based congestion control only (-sender_cc_only), with the
// built-in NSCC's default options, as in the evaluation: the default target
// delay, trimming enabled, and a base RTT that NACKs also update. It does not
// follow the options that change these (-target_q_delay,
// -disable_base_rtt_update_on_nack).
//
// The exact port needs three things that the spec does not give: native units
// (picoseconds and bytes), the size of a NACKed packet, and whether an ACK is
// for an RTS (request to send) packet (docs/pcm-plan.md §7 items 12 and 13).
// With P_SPEC_ONLY = 1 and -pcm_units spec, the handler uses only the spec's
// units and signals: times in 128 ns and ACK bytes in 256 B (truncated), one
// full packet for each NACK, and no knowledge of RTS packets. The simulator
// still gives it the current time, the window and the bytes in flight at each
// call, which the spec does not (docs/pcm-plan.md §7 items 10 and 11).
//
// Values that the built-in version updates on every packet are read here from
// running totals (SUM and MIN accumulators), so the handler stays correct when
// one call serves several ACKs and NACKs (-pcm_handler_time_ns). Then the
// ACKs are handled as one ACK (their bytes are added, one ECN mark counts for
// all of them, and the last RTT is used) and the NACKs as one NACK.

#include "uet_pcm.h"

#include <algorithm>
#include <cstdint>

PCM_ALGORITHM(nscc_legacy);
PCM_SIGNAL(T_ACK);
PCM_SIGNAL(S_ACK_BYTES);
PCM_SIGNAL(S_ACK_ECN);
PCM_SIGNAL(S_ACK_RTT);
PCM_SIGNAL(S_ACK_RTT_SUM);
PCM_SIGNAL(S_ACK_RTT_MIN);
PCM_SIGNAL(S_ACK_RTS);
PCM_SIGNAL(T_NACK);
PCM_SIGNAL(S_NACK_BYTES);
PCM_SIGNAL(S_NACK_RTT_MIN);
PCM_SIGNAL(S_CWND);
PCM_SIGNAL(S_INFLIGHT);
PCM_SIGNAL(S_NOW);
PCM_VARIABLE(V_BASE_RTT);
PCM_VARIABLE(V_ACHIEVED_BYTES);
PCM_VARIABLE(V_RECEIVED_BYTES);
PCM_VARIABLE(V_BYTES_IGNORED);
PCM_VARIABLE(V_BYTES_TO_IGNORE);
PCM_VARIABLE(V_FI_COUNT);
PCM_VARIABLE(V_TRIGGER_QA);
PCM_VARIABLE(V_QA_ENDTIME);
PCM_VARIABLE(V_INC_BYTES);
PCM_VARIABLE(V_AVG_DELAY);
PCM_VARIABLE(V_LAST_ADJUST_TIME);
PCM_VARIABLE(V_INCREASE);
PCM_VARIABLE(V_LAST_DEC_TIME);
PCM_VARIABLE(V_ACK_BYTES_SEEN);
PCM_VARIABLE(V_ACK_ECN_SEEN);
PCM_VARIABLE(V_ACK_RTT_SUM_SEEN);
PCM_VARIABLE(V_ACK_RTS_SEEN);
PCM_VARIABLE(V_NACKS_SEEN);
PCM_VARIABLE(V_NACK_BYTES_SEEN);
PCM_PARAMETER_UINT(P_MTU);
PCM_PARAMETER_UINT(P_MSS);
PCM_PARAMETER_UINT(P_LINKSPEED);
PCM_PARAMETER_UINT(P_NETWORK_RTT);
PCM_PARAMETER_UINT(P_QA_GATE);
PCM_PARAMETER_UINT(P_SPEC_ONLY);
PCM_PARAMETER_UINT(P_FIXED_MAX_CWND);

static uint64_t getVar(unsigned variable) {
    uet_uint_t value = 0;
    uet_get_variable_uint(variable, &value);
    return value;
}

// The change of a running total since the previous call.
static uint64_t sinceLastCall(unsigned signal, unsigned seen_variable) {
    const uint64_t total = uint64_t(uet_signal_get(signal));
    const uint64_t seen = getVar(seen_variable);
    uet_set_variable_uint(seen_variable, total);
    return total - seen;
}

// config.cpp
static double timeAsUs(uint64_t ps) { return (double)(ps / 1000000.0); }
static double timeAsSec(uint64_t ps) { return (double)ps / 1000000000000.0; }

PCM_HANDLER(nscc_legacy) {
    uet_trigmask_t fired = 0;
    uet_trigger_mask(&fired);

    // Signal units. Native: picoseconds and bytes. Spec: times in 128 ns and
    // uet_rx_ack_bytes in 256 B, truncated.
    const bool spec_only = P_SPEC_ONLY != 0;
    const uint64_t time_unit = spec_only ? 128000 : 1;
    const uint64_t ack_bytes_unit = spec_only ? 256 : 1;

    // UecSrc::initNsccParams.
    const uint16_t _mtu = uint16_t(P_MTU);
    const uint16_t _mss = uint16_t(P_MSS);
    const uint64_t linkspeed = P_LINKSPEED;
    const uint64_t _reference_network_linkspeed = 100000000000ULL;
    const uint64_t _reference_network_rtt = 12000000;
    const int64_t _reference_network_bdp =
        timeAsSec(_reference_network_rtt) * (_reference_network_linkspeed / 8);
    const uint64_t _network_rtt = P_NETWORK_RTT;
    const int64_t _network_bdp = timeAsSec(_network_rtt) * (linkspeed / 8);
    const int64_t _min_cwnd = _mtu;
    const uint64_t _target_Qdelay = _network_rtt * 0.75;
    const uint8_t _qa_gate = uint8_t(P_QA_GATE);
    const double _qa_threshold = 4 * _target_Qdelay;
    const double _scaling_factor_a = (double)_network_bdp / (double)_reference_network_bdp;
    const double _scaling_factor_b = (double)_target_Qdelay / (double)_reference_network_rtt;
    const double _alpha = 4.0 * _mss * _scaling_factor_a * _scaling_factor_b / _target_Qdelay;
    const double _fi = 5 * _mss * _scaling_factor_a;
    const double _eta = 0.15 * _mss * _scaling_factor_a;
    const double _gamma = 0.8;
    const double _fi_scale = .25 * _scaling_factor_a;
    const double _delay_alpha = 0.0125;
    const uint64_t _adjust_period_threshold = _network_rtt;
    const uint32_t _adjust_bytes_threshold = 8 * _mtu;

    // The sender reports an RTT only when the sample is valid, so S_ACK_RTT can
    // be stale; its running total changes only with a new sample.
    const bool ack_rtt_sample = sinceLastCall(S_ACK_RTT_SUM, V_ACK_RTT_SUM_SEEN) != 0;
    const uint64_t ack_rtt = uint64_t(uet_signal_get(S_ACK_RTT)) * time_unit;
    // An ACK for an RTS (request to send) packet since the last call, and since
    // the start. The spec has no signal for this.
    const bool is_rts = !spec_only && sinceLastCall(S_ACK_RTS, V_ACK_RTS_SEEN) != 0;
    const bool any_rts = !spec_only && uet_signal_get(S_ACK_RTS) != 0;

    // UecSrc::initNscc and update_base_rtt: the base RTT is the smallest RTT of
    // a NACK or of an ACK that is not for an RTS packet, and the largest window
    // is 1.5 times its bandwidth-delay product.
    uint64_t _base_rtt = getVar(V_BASE_RTT) ? getVar(V_BASE_RTT) : _network_rtt;
    auto update_base_rtt = [&](int64_t sample) {
        if (sample != UET_SIGNAL_MIN_EMPTY && uint64_t(sample) * time_unit < _base_rtt)
            _base_rtt = uint64_t(sample) * time_unit;
    };
    update_base_rtt(uet_signal_get(S_NACK_RTT_MIN));
    if (!any_rts) {
        // No ACK for an RTS packet until now: the smallest of all ACK samples.
        update_base_rtt(uet_signal_get(S_ACK_RTT_MIN));
    } else if (ack_rtt_sample && !is_rts) {
        // After one, S_ACK_RTT_MIN can include its RTT: only this call's sample.
        update_base_rtt(uet_signal_get(S_ACK_RTT));
    }
    uet_set_variable_uint(V_BASE_RTT, _base_rtt);
    // P_FIXED_MAX_CWND = 1 keeps the largest window at its starting value, as
    // nscc.yaml does, to measure the effect of that one difference.
    int64_t _bdp = timeAsSec(_network_rtt) * (linkspeed / 8);
    int64_t _maxwnd = 1.5 * _bdp;
    if (_base_rtt < _network_rtt && !P_FIXED_MAX_CWND) {
        _bdp = timeAsUs(_base_rtt) * linkspeed / 8000000;
        _maxwnd = 1.5 * _bdp;
    }

    int64_t _achieved_bytes = int64_t(getVar(V_ACHIEVED_BYTES));
    int64_t _received_bytes = int64_t(getVar(V_RECEIVED_BYTES));
    uint32_t _bytes_ignored = uint32_t(getVar(V_BYTES_IGNORED));
    uint32_t _bytes_to_ignore = uint32_t(getVar(V_BYTES_TO_IGNORE));
    uint32_t _fi_count = uint32_t(getVar(V_FI_COUNT));
    bool _trigger_qa = getVar(V_TRIGGER_QA) != 0;
    uint64_t _qa_endtime = getVar(V_QA_ENDTIME);
    uint32_t _inc_bytes = uint32_t(getVar(V_INC_BYTES));
    uint64_t _avg_delay = getVar(V_AVG_DELAY);
    uint64_t _last_adjust_time = getVar(V_LAST_ADJUST_TIME);
    bool _increase = getVar(V_INCREASE) != 0;
    uint64_t _last_dec_time = getVar(V_LAST_DEC_TIME);

    const uint64_t now = uint64_t(uet_signal_get(S_NOW)) * time_unit;
    const int64_t _in_flight = uet_signal_get(S_INFLIGHT);
    int64_t _cwnd = uet_signal_get(S_CWND);

    auto set_cwnd_bounds = [&] {
        if (_cwnd < _min_cwnd)
            _cwnd = _min_cwnd;
        if (_cwnd > _maxwnd)
            _cwnd = _maxwnd;
    };

    // UecSrc::update_delay with update_avg = true.
    auto update_delay = [&](uint64_t raw_rtt, bool skip) {
        uint64_t delay = raw_rtt - _base_rtt;
        if (skip == false && delay > _target_Qdelay) {
            _avg_delay = _delay_alpha * _base_rtt * 0.25 + (1 - _delay_alpha) * _avg_delay;
        } else {
            if (delay > 5 * _base_rtt) {
                double r = 0.0125;
                _avg_delay = r * delay + (1 - r) * _avg_delay;
            } else {
                _avg_delay = _delay_alpha * delay + (1 - _delay_alpha) * _avg_delay;
            }
        }
    };

    // UecSrc::quick_adapt.
    auto quick_adapt = [&](bool is_loss, bool skip, uint64_t delay) {
        bool qa_done_or_ignore = false;
        if (_bytes_ignored < _bytes_to_ignore && skip) {
            qa_done_or_ignore = true;
        } else if (now > _qa_endtime) {
            if (_qa_endtime != 0
                    && (_trigger_qa || is_loss || (delay > _qa_threshold))
                    && _achieved_bytes < (_maxwnd >> _qa_gate)) {
                _cwnd = std::max(_achieved_bytes, _min_cwnd);
                _bytes_to_ignore = _in_flight;
                _bytes_ignored = 0;
                _trigger_qa = false;
                qa_done_or_ignore = true;
            }
            _achieved_bytes = 0;
            _qa_endtime = now + _base_rtt + _target_Qdelay;
        }
        if (qa_done_or_ignore) {
            _inc_bytes = 0;
            _received_bytes = 0;
        }
        return qa_done_or_ignore;
    };

    if (fired & T_ACK) {
        // UecSrc::processAck.
        const uint64_t newly_recvd_bytes =
            sinceLastCall(S_ACK_BYTES, V_ACK_BYTES_SEEN) * ack_bytes_unit;
        const bool skip = sinceLastCall(S_ACK_ECN, V_ACK_ECN_SEEN) != 0;
        _achieved_bytes += newly_recvd_bytes;
        _received_bytes += newly_recvd_bytes;
        _bytes_ignored += newly_recvd_bytes;

        uint64_t delay = _avg_delay;
        if (ack_rtt_sample) {
            const uint64_t raw_rtt = ack_rtt;
            // An RTT this far from the network's RTT means that -pcm_units and
            // P_SPEC_ONLY do not agree. Stop, rather than run with wrong units.
            if (raw_rtt < _network_rtt / 64 || raw_rtt > _network_rtt * 1024) {
                uet_ccc_fatal(EINVAL);
                return;
            }
            if (raw_rtt >= _base_rtt) {
                update_delay(raw_rtt, skip);
                delay = raw_rtt - _base_rtt;
            } else {
                delay = _avg_delay;
            }
        }

        // UecSrc::updateCwndOnAck_NSCC.
        const uint32_t newly_acked_bytes = uint32_t(newly_recvd_bytes);
        if (!quick_adapt(false, skip, delay)) {
            if (!skip && delay >= _target_Qdelay) {
                // fair_increase
                _inc_bytes += _fi * newly_acked_bytes;
            } else if (!skip && delay < _target_Qdelay) {
                // proportional_increase, which starts with fast_increase
                bool fast = false;
                if (delay < 1000000) {
                    _fi_count += newly_acked_bytes;
                    if (_fi_count > _cwnd || _increase) {
                        _cwnd += newly_acked_bytes * _fi_scale;
                        _increase = true;
                        fast = true;
                    }
                } else {
                    _fi_count = 0;
                }
                if (!fast) {
                    _increase = false;
                    _inc_bytes += _alpha * newly_acked_bytes * (_target_Qdelay - delay);
                }
            } else if (skip && delay >= _target_Qdelay) {
                // multiplicative_decrease
                _increase = false;
                _fi_count = 0;
                uint64_t avg_delay = _avg_delay;
                if (avg_delay > _target_Qdelay) {
                    if (now - _last_dec_time > _base_rtt) {
                        _cwnd *= std::max(1 - _gamma * (avg_delay - _target_Qdelay) / avg_delay, 0.5);
                        _cwnd = std::max(_cwnd, _min_cwnd);
                        _last_dec_time = now;
                    }
                }
            }
            set_cwnd_bounds();
            if (_received_bytes > _adjust_bytes_threshold
                    || now - _last_adjust_time > _adjust_period_threshold) {
                // fulfill_adjustment
                _cwnd += _inc_bytes / _cwnd;
                if ((now - _last_adjust_time) >= _adjust_period_threshold) {
                    _cwnd += _eta;
                    _last_adjust_time = now;
                }
                _inc_bytes = 0;
                _received_bytes = 0;
            }
            set_cwnd_bounds();
        }
    }

    if (fired & T_NACK) {
        // UecSrc::updateCwndOnNack_NSCC, once for all NACKs since the last call.
        // The spec has no signal for the size of a NACKed packet.
        const uint64_t nacks = sinceLastCall(T_NACK, V_NACKS_SEEN);
        const int64_t nacked_bytes = spec_only
            ? int64_t(nacks * _mtu)
            : int64_t(sinceLastCall(S_NACK_BYTES, V_NACK_BYTES_SEEN));
        _bytes_ignored += nacked_bytes;
        for (uint64_t i = 0; i < nacks; i++)
            update_delay(_base_rtt + _network_rtt, true);
        _trigger_qa = true;
        if (!quick_adapt(true, true, 0)) {
            _cwnd -= nacked_bytes;
            set_cwnd_bounds();
        }
    }

    uet_set_variable_uint(V_ACHIEVED_BYTES, uint64_t(_achieved_bytes));
    uet_set_variable_uint(V_RECEIVED_BYTES, uint64_t(_received_bytes));
    uet_set_variable_uint(V_BYTES_IGNORED, _bytes_ignored);
    uet_set_variable_uint(V_BYTES_TO_IGNORE, _bytes_to_ignore);
    uet_set_variable_uint(V_FI_COUNT, _fi_count);
    uet_set_variable_uint(V_TRIGGER_QA, _trigger_qa);
    uet_set_variable_uint(V_QA_ENDTIME, _qa_endtime);
    uet_set_variable_uint(V_INC_BYTES, _inc_bytes);
    uet_set_variable_uint(V_AVG_DELAY, _avg_delay);
    uet_set_variable_uint(V_LAST_ADJUST_TIME, _last_adjust_time);
    uet_set_variable_uint(V_INCREASE, _increase);
    uet_set_variable_uint(V_LAST_DEC_TIME, _last_dec_time);
    uet_set_cwnd(unsigned(_cwnd));
}
