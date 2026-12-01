// -*- c-basic-offset: 4; indent-tabs-mode: nil -*-
// The TIMELY algorithm (algorithms/timely.{yaml,cpp}) on scripted ACKs and NACKs.
#include <cstdint>
#include <memory>
#include <optional>
#include <string>
#include <vector>

#include <gtest/gtest.h>
#include "pcm_runtime.h"

namespace {

// Parameter values these tests assume, so tuning timely.yaml can't break them.
// Rates are in 128 MiB/s units, times in 128-ns ticks.
constexpr double kMaxRate = 90, kMinRate = 1, kDelta = 2;
constexpr int64_t kTLow = 125, kTHigh = 200, kMinRtt = 100, kInterval = 100;
constexpr double kBeta = 0.8;

PcmSpec timelySpec(double smoothing = 0.0) {
    PcmSpec spec = pcmLoadSpecFile(std::string(PCM_ALGORITHMS_DIR) + "/timely.yaml");
    for (const std::string& p :
         {std::string("P_MAX_RATE=90"), std::string("P_MIN_RATE=1"), std::string("P_DELTA=2"),
          std::string("P_HAI_THRESHOLD=5"), std::string("P_T_LOW=125"),
          std::string("P_T_HIGH=200"), std::string("P_MIN_RTT=100"),
          std::string("P_UPDATE_INTERVAL=100"), std::string("P_BETA=0.8"),
          "P_SMOOTHING=" + std::to_string(smoothing), std::string("P_NACK_REDUCTION=0.5")})
        pcmOverrideParameter(spec, p);
    return spec;
}

// Passes ACKs and NACKs to the CCC, with the time in ticks, as UecSrc does. An
// RTT is reported only when given, as the sender does for invalid samples.
class FakeTimelySender {
public:
    explicit FakeTimelySender(double smoothing = 0.0)
        : _ccc(std::make_shared<const PcmAlgorithm>(timelySpec(smoothing)), 0) {}

    void ack(std::optional<int64_t> rtt) {
        std::vector<PcmSignalUpdate> u = {{pcmFindSignal("uet_rx_ack"), 1}};
        if (rtt)
            u.push_back({pcmFindSignal("uet_rx_ack_rtt"), *rtt});
        deliver(u);
    }
    void nack(int64_t rtt) {
        deliver({{pcmFindSignal("uet_rx_nack"), 1}, {pcmFindSignal("uet_rx_nack_rtt"), rtt}});
    }
    // Let an update interval pass.
    void wait(int64_t ticks = kInterval) { _ticks += ticks; }

    double rate() const { return std::get<double>(_ccc.variable(0)); }  // V_RATE
    double gradient() const { return std::get<double>(_ccc.variable(2)); }  // V_GRADIENT
    // The rate set with uet_set_send_rate, in 128 MiB/s units.
    double sentRate() const { return double(*_ccc.sendRate()) / (128.0 * 1024 * 1024); }
    const PcmCcc& ccc() const { return _ccc; }

private:
    void deliver(std::vector<PcmSignalUpdate> u) {
        _ticks += 1;
        u.push_back({pcmFindSignal("uet_time_current"), _ticks});
        _ccc.onEvent(u, PcmTime(_ticks) * 128000);
    }

    PcmCcc _ccc;
    int64_t _ticks = 0;
};

// A sender after its first ACK (at line rate) and one interval.
void start(FakeTimelySender& s) {
    s.ack(kMinRtt);
    s.wait();
}

}  // namespace

// timely.yaml as shipped, without the tests' parameter values.
TEST(PcmTimelyTest, Loads) {
    PcmCcc ccc(std::make_shared<const PcmAlgorithm>(
                   pcmLoadSpecFile(std::string(PCM_ALGORITHMS_DIR) + "/timely.yaml")),
               0);
    EXPECT_FALSE(ccc.inError());
    EXPECT_TRUE(ccc.algorithm().warnings().empty());
}

TEST(PcmTimelyTest, StartsAtMaxRate) {
    FakeTimelySender s;
    s.ack(150);
    EXPECT_DOUBLE_EQ(s.rate(), kMaxRate);
    EXPECT_DOUBLE_EQ(s.sentRate(), kMaxRate);
}

TEST(PcmTimelyTest, LowRttAddsDelta) {
    FakeTimelySender s;
    start(s);
    s.ack(200);  // gradient > 0: cut
    s.wait();
    const double before = s.rate();
    s.ack(kTLow - 1);
    EXPECT_DOUBLE_EQ(s.rate(), before + kDelta);
}

TEST(PcmTimelyTest, HighRttCutsByThresholdFormula) {
    FakeTimelySender s;
    start(s);
    s.ack(400);
    EXPECT_DOUBLE_EQ(s.rate(), kMaxRate * (1 - kBeta * (1 - double(kTHigh) / 400)));
}

TEST(PcmTimelyTest, RisingRttCutsByGradient) {
    FakeTimelySender s;
    start(s);
    s.ack(150);  // gradient (150 - 100) / 100 = 0.5
    EXPECT_DOUBLE_EQ(s.gradient(), 0.5);
    EXPECT_DOUBLE_EQ(s.rate(), kMaxRate * (1 - kBeta * 0.5));
}

TEST(PcmTimelyTest, GradientIsSmoothed) {
    FakeTimelySender s(0.75);
    start(s);
    s.ack(180);  // diff 80, normalized 0.8; smoothed 0.25 * 0.8
    EXPECT_DOUBLE_EQ(s.gradient(), 0.2);
}

// A falling RTT adds delta; after P_HAI_THRESHOLD such updates in a row, 5 * delta.
TEST(PcmTimelyTest, FallingRttAddsDeltaThenHyperactive) {
    FakeTimelySender s;
    start(s);
    s.ack(190);  // rising: cut
    s.wait();
    std::vector<double> steps;
    for (int64_t rtt = 180; rtt >= 130; rtt -= 10) {
        const double before = s.rate();
        s.ack(rtt);
        steps.push_back(s.rate() - before);
        s.wait();
    }
    ASSERT_EQ(steps.size(), 6u);
    for (int i = 0; i < 4; i++)
        EXPECT_NEAR(steps[i], kDelta, 1e-9) << i;
    EXPECT_NEAR(steps[4], 5 * kDelta, 1e-9);
    EXPECT_NEAR(steps[5], 5 * kDelta, 1e-9);
}

TEST(PcmTimelyTest, AtMostOneUpdatePerInterval) {
    FakeTimelySender s;
    start(s);
    s.ack(400);
    const double after_first = s.rate();
    s.ack(400);  // too soon
    EXPECT_DOUBLE_EQ(s.rate(), after_first);
    s.wait();
    s.ack(400);
    EXPECT_LT(s.rate(), after_first);
}

// An ACK without a new RTT sample must not reuse the last one.
TEST(PcmTimelyTest, AckWithoutRttSampleChangesNothing) {
    FakeTimelySender s;
    start(s);
    s.ack(400);
    const double after = s.rate();
    s.wait();
    s.ack(std::nullopt);
    EXPECT_DOUBLE_EQ(s.rate(), after);
}

TEST(PcmTimelyTest, HighRttNackCutsByNackReduction) {
    FakeTimelySender s;
    start(s);
    const double gradient = s.gradient();
    s.nack(kTHigh + 1);
    EXPECT_DOUBLE_EQ(s.rate(), kMaxRate * 0.5);
    EXPECT_DOUBLE_EQ(s.gradient(), gradient);  // NACKs don't touch the gradient
}

TEST(PcmTimelyTest, LowRttNackChangesNothing) {
    FakeTimelySender s;
    start(s);
    s.nack(kTHigh - 1);
    EXPECT_DOUBLE_EQ(s.rate(), kMaxRate);
}

TEST(PcmTimelyTest, RateStaysWithinBounds) {
    FakeTimelySender s;
    start(s);
    for (int i = 0; i < 20; i++) {
        s.nack(kTHigh + 1);
        s.wait();
    }
    EXPECT_DOUBLE_EQ(s.rate(), kMinRate);
    EXPECT_DOUBLE_EQ(s.sentRate(), kMinRate);
    for (int i = 0; i < 100; i++) {
        s.ack(kTLow - 1);
        s.wait();
    }
    EXPECT_DOUBLE_EQ(s.rate(), kMaxRate);
    EXPECT_FALSE(s.ccc().inError());
}

// A rate below one unit is sent as 1: 0 would put the CCC in ERROR.
TEST(PcmTimelyTest, RateBelowOneUnitSendsOne) {
    PcmSpec spec = timelySpec();
    pcmOverrideParameter(spec, "P_MIN_RATE=0.2");
    PcmCcc ccc(std::make_shared<const PcmAlgorithm>(std::move(spec)), 0);
    int64_t ticks = 0;
    for (int i = 0; i < 20; i++) {
        ticks += kInterval + 1;
        ccc.onEvent({{pcmFindSignal("uet_rx_nack"), 1}, {pcmFindSignal("uet_rx_nack_rtt"), 300},
                     {pcmFindSignal("uet_time_current"), ticks}},
                    PcmTime(ticks) * 128000);
    }
    EXPECT_DOUBLE_EQ(std::get<double>(ccc.variable(0)), 0.2);
    EXPECT_EQ(*ccc.sendRate(), uint64_t(128) * 1024 * 1024);
    EXPECT_FALSE(ccc.inError());
}

TEST(PcmTimelyTest, CccsAreIndependent) {
    FakeTimelySender a, b;
    start(a);
    start(b);
    a.ack(400);
    EXPECT_LT(a.rate(), kMaxRate);
    EXPECT_DOUBLE_EQ(b.rate(), kMaxRate);
}
