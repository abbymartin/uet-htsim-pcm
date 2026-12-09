// -*- c-basic-offset: 4; indent-tabs-mode: nil -*-
// nscc_legacy (algorithms/nscc_legacy.{yaml,cpp}) on scripted ACKs and NACKs.
// datacenter/pcm_exact_match.sh checks the port in native units against the
// built-in NSCC. These tests check what that script does not: the spec-only
// mode, the stop on wrong units, and a call that serves several ACKs.
#include <memory>
#include <string>
#include <variant>
#include <vector>

#include <gtest/gtest.h>

#include "pcm_runtime.h"
#include "pcm_trigger.h"

namespace {

constexpr int64_t kTick = kPcmTimeUnitPs;  // 128 ns, the spec's time unit
constexpr int64_t kMtu = 4150;
constexpr int64_t kStartCwnd = 262926;     // 1.5 times the BDP of the evaluation network

const PcmSignalInfo* sig(const char* name) { return pcmFindSignal(name); }

// Stands in for the sender: passes ACKs and NACKs to the CCC with the current
// window, and takes the window the handler sets, as UecSrc does. The tests
// give byte counts in bytes and times in spec time units; the sender converts
// them to the units of the CCC, as UecSrc does.
class FakeSender {
public:
    FakeSender(PcmUnits units, bool spec_only)
        : _spec(units == PcmUnits::SPEC), _ccc(algo(spec_only), 0, "", units) {
        PcmCcc::print_errors = false;
        _ccc.setScheduler([this](PcmTime when) { _wake = when; }, 0);
    }

    void ack(int64_t ticks, int64_t bytes, int64_t rtt_ticks, bool ecn) {
        deliver(ticks, {{sig("uet_rx_ack"), 1},
                        {sig("uet_rx_ack_bytes"), _spec ? bytes / 256 : bytes},
                        {sig("uet_rx_ack_ecn"), ecn ? 1 : 0},
                        {sig("uet_rx_ack_rtt"), _spec ? rtt_ticks : rtt_ticks * kTick},
                        {sig("uet_rx_ack_vend_htsim_rts"), 0}});
    }
    void nack(int64_t ticks, int64_t rtt_ticks) {
        deliver(ticks, {{sig("uet_rx_nack"), 1},
                        {sig("uet_rx_nack_vend_htsim_bytes"), kMtu},
                        {sig("uet_rx_nack_rtt"), _spec ? rtt_ticks : rtt_ticks * kTick}});
    }
    // The timer event the CCC asked for, if it is due.
    void timer(int64_t ticks) {
        if (_wake && *_wake <= PcmTime(ticks * kTick)) {
            const PcmTime when = *_wake;
            _wake.reset();
            const uint64_t before = _ccc.counters().cwnd_updates;
            _ccc.onTimer(when);
            takeCwnd(before);
        }
    }

    int64_t cwnd() const { return _cwnd; }
    uint64_t variable(const std::string& macro) const {
        const auto& vars = _ccc.algorithm().spec().variables;
        for (size_t i = 0; i < vars.size(); i++)
            if (vars[i].macro == macro)
                return std::get<uint64_t>(_ccc.variable(i));
        ADD_FAILURE() << "no variable " << macro;
        return 0;
    }
    PcmCcc& ccc() { return _ccc; }

private:
    static std::shared_ptr<const PcmAlgorithm> algo(bool spec_only) {
        PcmSpec spec = pcmLoadSpecFile(std::string(PCM_ALGORITHMS_DIR) + "/nscc_legacy.yaml");
        pcmOverrideParameter(spec, std::string("P_SPEC_ONLY=") + (spec_only ? "1" : "0"));
        return std::make_shared<const PcmAlgorithm>(std::move(spec));
    }
    void deliver(int64_t ticks, std::vector<PcmSignalUpdate> u) {
        u.push_back({sig("uet_tx_cwnd"), _cwnd});
        u.push_back({sig("uet_tx_inflight_bytes"), _cwnd / 2});
        const uint64_t before = _ccc.counters().cwnd_updates;
        _ccc.onEvent(u, PcmTime(ticks * kTick));
        takeCwnd(before);
    }
    void takeCwnd(uint64_t updates_before) {
        if (_ccc.counters().cwnd_updates != updates_before)
            _cwnd = int64_t(*_ccc.cwnd());
    }

    bool _spec;
    PcmCcc _ccc;
    int64_t _cwnd = kStartCwnd;
    std::optional<PcmTime> _wake;
};

}  // namespace

TEST(PcmNsccLegacyTest, Loads) {
    PcmCcc ccc(std::make_shared<const PcmAlgorithm>(
                   pcmLoadSpecFile(std::string(PCM_ALGORITHMS_DIR) + "/nscc_legacy.yaml")),
               0);
    EXPECT_FALSE(ccc.inError());
    EXPECT_TRUE(ccc.algorithm().warnings().empty());
}

// When every time is a whole number of 128 ns, every ACK a whole number of
// 256 B and every NACKed packet a full packet, spec units lose nothing: the
// spec-only mode must set the same windows as the native mode.
TEST(PcmNsccLegacyTest, SpecOnlyEqualsNativeOnWholeUnits) {
    FakeSender native(PcmUnits::NATIVE, false);
    FakeSender spec(PcmUnits::SPEC, true);
    uint32_t r = 1;
    auto next = [&r](uint32_t n) {  // a fixed sequence of numbers below n
        r = r * 1664525u + 1013904223u;
        return int64_t((r >> 8) % n);
    };
    bool changed = false;
    int64_t t = 0;
    for (int i = 0; i < 2000; i++) {
        t += 1 + next(40);
        if (next(10) == 0) {
            const int64_t rtt = 110 + next(150);
            native.nack(t, rtt);
            spec.nack(t, rtt);
        } else {
            // RTTs from below the network's 14 us (110 units) to well above the
            // target delay, with an ECN mark on the long ones.
            const int64_t bytes = 256 * (1 + next(64)), rtt = 60 + next(300);
            const bool ecn = rtt >= 180;
            native.ack(t, bytes, rtt, ecn);
            spec.ack(t, bytes, rtt, ecn);
        }
        ASSERT_FALSE(native.ccc().inError());
        ASSERT_FALSE(spec.ccc().inError());
        ASSERT_EQ(native.cwnd(), spec.cwnd()) << "after event " << i;
        changed = changed || native.cwnd() != kStartCwnd;
    }
    EXPECT_TRUE(changed);
    // The script made the algorithm both lower and raise the window.
    EXPECT_GT(native.variable("V_LAST_DEC_TIME"), 0u);
    EXPECT_GT(native.variable("V_LAST_ADJUST_TIME"), 0u);
    EXPECT_EQ(native.variable("V_BASE_RTT"), uint64_t(60 * kTick));
}

// -pcm_units and P_SPEC_ONLY that do not agree stop the CCC at the first RTT
// sample, rather than run with wrong units.
TEST(PcmNsccLegacyTest, WrongUnitsStopTheCcc) {
    FakeSender spec_units_native_handler(PcmUnits::SPEC, false);
    spec_units_native_handler.ack(10, 4096, 110, false);
    EXPECT_TRUE(spec_units_native_handler.ccc().inError());

    FakeSender native_units_spec_handler(PcmUnits::NATIVE, true);
    native_units_spec_handler.ack(10, 4096, 110, false);
    EXPECT_TRUE(native_units_spec_handler.ccc().inError());

    FakeSender right(PcmUnits::NATIVE, false);
    right.ack(10, 4096, 110, false);
    EXPECT_FALSE(right.ccc().inError());
}

// With a handler time, the ACKs that arrive during a call are served by one
// later call. It must count the bytes of all of them.
TEST(PcmNsccLegacyTest, OneCallCountsTheBytesOfSeveralAcks) {
    FakeSender s(PcmUnits::NATIVE, false);
    s.ccc().setHandlerTime(10 * kTick);
    s.ack(10, 4096, 110, false);  // call 1; busy until 20
    s.ack(12, 4096, 110, false);
    s.ack(14, 8192, 110, false);
    EXPECT_EQ(s.ccc().counters().invocations, 1u);
    EXPECT_EQ(s.variable("V_RECEIVED_BYTES"), 4096u);
    s.timer(20);                  // call 1 ends; call 2 serves the two other ACKs
    EXPECT_EQ(s.ccc().counters().invocations, 2u);
    EXPECT_EQ(s.variable("V_RECEIVED_BYTES"), 4096u + 4096u + 8192u);
}
