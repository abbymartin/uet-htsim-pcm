// -*- c-basic-offset: 4; indent-tabs-mode: nil -*-
// The DCQCN algorithm (algorithms/dcqcn.{yaml,cpp}) on scripted ACKs, NACKs
// and timer calls.
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

#include <gtest/gtest.h>
#include "pcm_runtime.h"

namespace {

// Parameter values these tests assume, so tuning dcqcn.yaml can't break them.
// Rates are fractions of the line rate (90 units); times are 128-ns ticks.
constexpr double kLineRate = 90, kG = 0.0625, kRai = 0.1, kRhai = 0.2, kMinRate = 0.05;
constexpr int64_t kPeriod = 100, kCnpInterval = 50;

PcmSpec dcqcnSpec(double min_rate = kMinRate, int64_t period = kPeriod) {
    PcmSpec spec = pcmLoadSpecFile(std::string(PCM_ALGORITHMS_DIR) + "/dcqcn.yaml");
    for (const std::string& p :
         {std::string("P_LINE_RATE=90"), std::string("P_G=0.0625"),
          "P_UPDATE_PERIOD=" + std::to_string(period), std::string("P_CNP_INTERVAL=50"),
          std::string("P_RECOVERY_THRESHOLD=2"), std::string("P_RAI=0.1"),
          std::string("P_RHAI=0.2"), "P_MIN_RATE=" + std::to_string(min_rate)})
        pcmOverrideParameter(spec, p);
    return spec;
}

// Passes ACKs, NACKs and timer calls to the CCC at given times (in ticks).
class FakeDcqcnSender {
public:
    explicit FakeDcqcnSender(double min_rate = kMinRate, int64_t period = kPeriod)
        : _ccc(std::make_shared<const PcmAlgorithm>(dcqcnSpec(min_rate, period)), 0) {}

    void ack(int64_t t, bool ecn) {
        deliver(t, {{pcmFindSignal("uet_rx_ack"), 1}, {pcmFindSignal("uet_rx_ack_ecn"), ecn}});
    }
    void nack(int64_t t, bool ecn) {
        deliver(t, {{pcmFindSignal("uet_rx_nack"), 1}, {pcmFindSignal("uet_rx_nack_ecn"), ecn}});
    }
    // A call that only runs the timers. The YAML's time trigger makes such calls
    // without an ACK; an unmarked ACK runs the same code, independent of the
    // trigger's period.
    void timer(int64_t t) { ack(t, false); }

    double alpha() const { return std::get<double>(_ccc.variable(0)); }
    double rate() const { return std::get<double>(_ccc.variable(1)); }
    double target() const { return std::get<double>(_ccc.variable(2)); }
    // The rate set with uet_set_send_rate, in 128 MiB/s units.
    double sentRate() const { return double(*_ccc.sendRate()) / (128.0 * 1024 * 1024); }
    const PcmCcc& ccc() const { return _ccc; }

private:
    void deliver(int64_t t, std::vector<PcmSignalUpdate> u) {
        u.push_back({pcmFindSignal("uet_time_current"), t});
        _ccc.onEvent(u, PcmTime(t) * 128000 + 1);
    }

    PcmCcc _ccc;
};

}  // namespace

// dcqcn.yaml as shipped, without the tests' parameter values.
TEST(PcmDcqcnTest, Loads) {
    PcmCcc ccc(std::make_shared<const PcmAlgorithm>(
                   pcmLoadSpecFile(std::string(PCM_ALGORITHMS_DIR) + "/dcqcn.yaml")),
               0);
    EXPECT_FALSE(ccc.inError());
    EXPECT_TRUE(ccc.algorithm().warnings().empty());
}

TEST(PcmDcqcnTest, StartsAtLineRate) {
    FakeDcqcnSender s;
    s.ack(1, false);
    EXPECT_DOUBLE_EQ(s.rate(), 1.0);
    EXPECT_DOUBLE_EQ(s.sentRate(), kLineRate);
}

// A mark cuts the rate by alpha / 2 (alpha starts at 1) and saves the target.
TEST(PcmDcqcnTest, MarkCutsRate) {
    FakeDcqcnSender s;
    s.ack(1, true);
    EXPECT_DOUBLE_EQ(s.rate(), 0.5);
    EXPECT_DOUBLE_EQ(s.target(), 1.0);
    EXPECT_DOUBLE_EQ(s.sentRate(), kLineRate / 2);

    FakeDcqcnSender n;
    n.nack(1, true);
    EXPECT_DOUBLE_EQ(n.rate(), 0.5);
}

TEST(PcmDcqcnTest, UnmarkedFeedbackDoesNotCut) {
    FakeDcqcnSender s;
    s.ack(1, false);
    s.nack(2, false);
    EXPECT_DOUBLE_EQ(s.rate(), 1.0);
}

TEST(PcmDcqcnTest, AtMostOneCutPerCnpInterval) {
    FakeDcqcnSender s;
    s.ack(1, true);
    s.ack(1 + kCnpInterval - 1, true);
    EXPECT_DOUBLE_EQ(s.rate(), 0.5);
    s.ack(1 + kCnpInterval, true);
    EXPECT_DOUBLE_EQ(s.rate(), 0.25);
    EXPECT_DOUBLE_EQ(s.target(), 0.5);
}

TEST(PcmDcqcnTest, AlphaFollowsMarksPerPeriod) {
    FakeDcqcnSender s;
    s.ack(0, false);
    s.timer(kPeriod);  // no mark in the period
    EXPECT_DOUBLE_EQ(s.alpha(), 1 - kG);
    s.ack(kPeriod + 10, true);
    s.timer(2 * kPeriod);  // a mark in the period
    EXPECT_DOUBLE_EQ(s.alpha(), (1 - kG) * (1 - kG) + kG);
}

// After a cut: P_RECOVERY_THRESHOLD steps of fast recovery (halfway to the
// target), then active increase (target += RAI), then hyperactive (target += RHAI).
TEST(PcmDcqcnTest, RecoveryStages) {
    FakeDcqcnSender s;
    s.ack(0, true);             // rate 0.5, target 1
    s.ack(kCnpInterval, true);  // rate 0.25, target 0.5
    double rate = 0.25, target = 0.5;
    const double targets[] = {0.5, 0.5, 0.5 + kRai, 0.5 + 2 * kRai,
                              0.5 + 2 * kRai + kRhai, 1.0};
    for (int i = 0; i < 6; i++) {
        s.timer((i + 1) * kPeriod);
        target = targets[i];
        rate = (target + rate) / 2;
        EXPECT_NEAR(s.target(), target, 1e-12) << i;
        EXPECT_NEAR(s.rate(), rate, 1e-12) << i;
    }
}

TEST(PcmDcqcnTest, MarkRestartsRecovery) {
    FakeDcqcnSender s;
    s.ack(0, true);
    for (int i = 1; i <= 3; i++)
        s.timer(i * kPeriod);  // into active increase
    const double before = s.rate();
    s.ack(3 * kPeriod + 1, true);
    EXPECT_DOUBLE_EQ(s.target(), before);
    s.timer(4 * kPeriod);  // fast recovery again: target unchanged
    EXPECT_DOUBLE_EQ(s.target(), before);
}

TEST(PcmDcqcnTest, RateStaysWithinBounds) {
    // A long timer period, so that only the marks act at first.
    const int64_t period = 100000;
    FakeDcqcnSender s(kMinRate, period);
    for (int i = 0; i < 20; i++)
        s.ack(i * kCnpInterval, true);
    EXPECT_DOUBLE_EQ(s.rate(), kMinRate);
    for (int i = 1; i <= 40; i++)
        s.timer(i * period);
    EXPECT_NEAR(s.rate(), 1.0, 1e-6);  // halfway to the target each step
    EXPECT_FALSE(s.ccc().inError());
}

// A rate below one unit is sent as 1: 0 would put the CCC in ERROR.
TEST(PcmDcqcnTest, RateBelowOneUnitSendsOne) {
    FakeDcqcnSender s(0.001, 100000);
    for (int i = 0; i < 20; i++)
        s.ack(i * kCnpInterval, true);
    EXPECT_LT(s.rate() * kLineRate, 0.5);
    EXPECT_DOUBLE_EQ(s.sentRate(), 1.0);
    EXPECT_FALSE(s.ccc().inError());
}

TEST(PcmDcqcnTest, CccsAreIndependent) {
    FakeDcqcnSender a, b;
    a.ack(1, true);
    b.ack(1, false);
    EXPECT_DOUBLE_EQ(a.rate(), 0.5);
    EXPECT_DOUBLE_EQ(b.rate(), 1.0);
}
