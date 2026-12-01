// -*- c-basic-offset: 4; indent-tabs-mode: nil -*-
//
// Swift (Kumar et al., SIGCOMM 2020): a delay-based window.
// - Target delay: base + flow scaling (larger for smaller windows) + hops.
// - RTT below target: cwnd grows by P_AI packets per RTT (by P_AI * acked
//   bytes when below one packet).
// - RTT above target, at most once per RTT: cwnd *= max(1 - beta *
//   (RTT - target) / RTT, 1 - max_mdf). A NACK with RTT above target cuts too.
// - Below one packet, the window is one packet and the flow is paced at
//   cwnd / RTT, i.e. one packet every RTT * MSS / cwnd.
// Differs from the paper: one window rather than separate fabric and endpoint
// windows, and NACKs cut only on RTT, since the sender gives no retransmit
// signal.

#include "uet_pcm.h"

#include <algorithm>
#include <cmath>

PCM_ALGORITHM(swift);
PCM_SIGNAL(T_ACK);
PCM_SIGNAL(S_ACK_BYTES);
PCM_SIGNAL(S_ACK_RTT);
PCM_SIGNAL(S_ACK_RTT_SUM);
PCM_SIGNAL(T_NACK);
PCM_SIGNAL(S_NACK_RTT);
PCM_SIGNAL(S_NACK_RTT_SUM);
PCM_SIGNAL(S_NOW);
PCM_SIGNAL(S_CWND);
PCM_VARIABLE(V_CWND);
PCM_VARIABLE(V_SMOOTHED_RTT);
PCM_VARIABLE(V_LAST_DECREASE);
PCM_VARIABLE(V_HAS_DECREASED);
PCM_VARIABLE(V_DECREASE_INTERVAL);
PCM_VARIABLE(V_ACK_RTT_SUM);
PCM_VARIABLE(V_NACK_RTT_SUM);
PCM_PARAMETER_UINT(P_MSS);
PCM_PARAMETER_FLOAT(P_MIN_CWND);
PCM_PARAMETER_UINT(P_MAX_CWND);
PCM_PARAMETER_UINT(P_INITIAL_CWND);
PCM_PARAMETER_UINT(P_BASE_DELAY);
PCM_PARAMETER_UINT(P_FS_RANGE);
PCM_PARAMETER_FLOAT(P_HOP_DELAY);
PCM_PARAMETER_UINT(P_HOP_COUNT);
PCM_PARAMETER_FLOAT(P_AI);
PCM_PARAMETER_FLOAT(P_BETA);
PCM_PARAMETER_FLOAT(P_MAX_MDF);
PCM_PARAMETER_FLOAT(P_RATE_SCALE);
PCM_PARAMETER_UINT(P_MAX_RATE);

namespace {

// A new RTT sample from `rtt`, or 0. The sender reports an RTT only when the
// sample is valid, so `rtt` can be stale; its running sum changes only with a
// new sample.
uet_uint_t newRtt(unsigned rtt, unsigned rtt_sum, unsigned sum_var) {
    uet_uint_t seen;
    const uet_uint_t sum = uet_uint_t(uet_signal_get(rtt_sum));
    uet_get_variable_uint(sum_var, &seen);
    if (sum == seen)
        return 0;
    uet_set_variable_uint(sum_var, sum);
    return uet_uint_t(std::max<uet_int_t>(0, uet_signal_get(rtt)));
}

}  // namespace

PCM_HANDLER(swift) {
    uet_trigmask_t fired = 0;
    uet_trigger_mask(&fired);
    const uet_uint_t now = uet_uint_t(std::max<uet_int_t>(0, uet_signal_get(S_NOW)));

    uet_float_t cwnd_var;
    uet_uint_t srtt, last_decrease, has_decreased, decrease_interval;
    uet_get_variable_float(V_CWND, &cwnd_var);
    uet_get_variable_uint(V_SMOOTHED_RTT, &srtt);
    uet_get_variable_uint(V_LAST_DECREASE, &last_decrease);
    uet_get_variable_uint(V_HAS_DECREASED, &has_decreased);
    uet_get_variable_uint(V_DECREASE_INTERVAL, &decrease_interval);

    const double mss = std::max(1.0, double(P_MSS));
    const double min_cwnd = std::max(1.0, double(P_MIN_CWND));
    const double max_cwnd = std::max(min_cwnd, double(P_MAX_CWND));
    double cwnd = cwnd_var;
    if (cwnd <= 0) {
        // First call: the sender's window, or P_INITIAL_CWND.
        const uet_int_t w = uet_signal_get(S_CWND);
        cwnd = w > 0 ? double(w) : double(P_INITIAL_CWND);
    }

    // Flow-scaling delay, from 0 at 100 packets up to P_FS_RANGE at 0.1 packet.
    const double fs_alpha = double(P_FS_RANGE) / (1.0 / std::sqrt(0.1) - 1.0 / std::sqrt(100.0));
    const double fs_beta = -fs_alpha / std::sqrt(100.0);
    const double fs_delay = std::clamp(fs_alpha / std::sqrt(std::max(0.001, cwnd / mss)) + fs_beta,
                                       0.0, double(P_FS_RANGE));
    const double target = double(P_BASE_DELAY) + fs_delay + double(P_HOP_COUNT) * P_HOP_DELAY;

    auto decrease = [&](uet_uint_t rtt) {
        const bool allowed = !has_decreased || now - last_decrease >= decrease_interval;
        if (!allowed)
            return;
        cwnd *= std::max(1.0 - P_BETA * (double(rtt) - target) / double(rtt), 1.0 - P_MAX_MDF);
        last_decrease = now;
        decrease_interval = std::max(srtt, rtt);
        has_decreased = 1;
    };

    if (fired & T_ACK) {
        if (const uet_uint_t rtt = newRtt(S_ACK_RTT, S_ACK_RTT_SUM, V_ACK_RTT_SUM)) {
            srtt = srtt == 0 ? rtt : uet_uint_t(0.875 * double(srtt) + 0.125 * double(rtt));
            if (double(rtt) < target) {
                // ACK bytes are in 256-byte units.
                const double acked = 256.0 * double(std::max<uet_int_t>(0, uet_signal_get(S_ACK_BYTES)));
                cwnd += cwnd >= mss ? mss * P_AI * acked / cwnd : P_AI * acked;
            } else {
                decrease(rtt);
            }
        }
    }
    if (fired & T_NACK) {
        if (const uet_uint_t rtt = newRtt(S_NACK_RTT, S_NACK_RTT_SUM, V_NACK_RTT_SUM))
            if (double(rtt) >= target)
                decrease(rtt);
    }

    cwnd = std::clamp(cwnd, min_cwnd, max_cwnd);
    uet_set_variable_float(V_CWND, cwnd);
    uet_set_variable_uint(V_SMOOTHED_RTT, srtt);
    uet_set_variable_uint(V_LAST_DECREASE, last_decrease);
    uet_set_variable_uint(V_HAS_DECREASED, has_decreased);
    uet_set_variable_uint(V_DECREASE_INTERVAL, decrease_interval);

    uet_set_cwnd(unsigned(std::max(cwnd, mss)));
    // Below one packet, pace at cwnd per RTT; rates below one unit round up to 1.
    if (cwnd < mss && srtt > 0)
        uet_set_send_rate(unsigned(std::max(1.0, std::round(cwnd / double(srtt) * P_RATE_SCALE))));
    else
        uet_set_send_rate(unsigned(std::max<uet_uint_t>(1, P_MAX_RATE)));
}
