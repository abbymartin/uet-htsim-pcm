// -*- c-basic-offset: 4; indent-tabs-mode: nil -*-
//
// TIMELY (Mittal et al., SIGCOMM 2015): a send rate from RTT samples. At most
// once per P_UPDATE_INTERVAL:
//   RTT < T_LOW:          rate += delta
//   RTT > T_HIGH:         rate *= 1 - beta * (1 - T_HIGH / RTT)
//   gradient <= 0:        rate += N * delta (N = 5 after P_HAI_THRESHOLD in a row)
//   gradient > 0:         rate *= 1 - beta * gradient
// The gradient is the smoothed RTT difference between updates over P_MIN_RTT.
// Differs from the paper: updates once per interval rather than per completion
// event, and a NACK with RTT > T_HIGH cuts the rate by P_NACK_REDUCTION.

#include "uet_pcm.h"

#include <algorithm>
#include <cmath>

PCM_ALGORITHM(timely);
PCM_SIGNAL(T_ACK);
PCM_SIGNAL(S_ACK_RTT);
PCM_SIGNAL(S_ACK_RTT_SUM);
PCM_SIGNAL(T_NACK);
PCM_SIGNAL(S_NACK_RTT);
PCM_SIGNAL(S_NACK_RTT_SUM);
PCM_SIGNAL(S_NOW);
PCM_VARIABLE(V_RATE);
PCM_VARIABLE(V_PREV_RTT);
PCM_VARIABLE(V_GRADIENT);
PCM_VARIABLE(V_LAST_UPDATE);
PCM_VARIABLE(V_NEG_COUNT);
PCM_VARIABLE(V_ACK_RTT_SUM);
PCM_VARIABLE(V_NACK_RTT_SUM);
PCM_PARAMETER_FLOAT(P_MAX_RATE);
PCM_PARAMETER_FLOAT(P_MIN_RATE);
PCM_PARAMETER_FLOAT(P_DELTA);
PCM_PARAMETER_UINT(P_HAI_THRESHOLD);
PCM_PARAMETER_UINT(P_T_LOW);
PCM_PARAMETER_UINT(P_T_HIGH);
PCM_PARAMETER_UINT(P_MIN_RTT);
PCM_PARAMETER_UINT(P_UPDATE_INTERVAL);
PCM_PARAMETER_FLOAT(P_BETA);
PCM_PARAMETER_FLOAT(P_SMOOTHING);
PCM_PARAMETER_FLOAT(P_NACK_REDUCTION);

PCM_HANDLER(timely) {
    uet_trigmask_t fired = 0;
    uet_trigger_mask(&fired);
    const bool ack = (fired & T_ACK) != 0;
    const bool nack = (fired & T_NACK) != 0;
    if (!ack && !nack)
        return;

    // The sender reports an RTT only when the sample is valid, so S_*_RTT can be
    // stale; its running sum changes only with a new sample.
    uet_uint_t rtt_sum_seen;
    const unsigned sum_var = ack ? V_ACK_RTT_SUM : V_NACK_RTT_SUM;
    const uet_uint_t rtt_sum = uet_uint_t(uet_signal_get(ack ? S_ACK_RTT_SUM : S_NACK_RTT_SUM));
    uet_get_variable_uint(sum_var, &rtt_sum_seen);
    if (rtt_sum == rtt_sum_seen)
        return;
    uet_set_variable_uint(sum_var, rtt_sum);
    const uet_int_t raw_rtt = uet_signal_get(ack ? S_ACK_RTT : S_NACK_RTT);
    if (raw_rtt <= 0)
        return;
    const double rtt = double(raw_rtt);
    const uet_uint_t now = uet_uint_t(std::max<uet_int_t>(0, uet_signal_get(S_NOW)));

    uet_float_t rate, gradient;
    uet_uint_t prev_rtt, last_update, neg_count;
    uet_get_variable_float(V_RATE, &rate);
    uet_get_variable_float(V_GRADIENT, &gradient);
    uet_get_variable_uint(V_PREV_RTT, &prev_rtt);
    uet_get_variable_uint(V_LAST_UPDATE, &last_update);
    uet_get_variable_uint(V_NEG_COUNT, &neg_count);

    const double beta = std::clamp(double(P_BETA), 0.0, 1.0);
    if (rate <= 0) {
        // First call: start at line rate.
        rate = P_MAX_RATE;
        prev_rtt = uet_uint_t(raw_rtt);
        last_update = now;
    } else if (now - last_update >= std::max<uet_uint_t>(1, P_UPDATE_INTERVAL)) {
        last_update = now;
        if (!ack) {
            // NACKs don't update the gradient.
            if (rtt > double(P_T_HIGH))
                rate *= 1.0 - std::clamp(double(P_NACK_REDUCTION), 0.0, 1.0);
        } else {
            const double s = std::clamp(double(P_SMOOTHING), 0.0, 1.0);
            const double diff = rtt - double(prev_rtt);
            gradient = s * gradient + (1.0 - s) * diff / double(std::max<uet_uint_t>(1, P_MIN_RTT));
            prev_rtt = uet_uint_t(raw_rtt);

            if (rtt < double(P_T_LOW)) {
                rate += P_DELTA;
            } else if (rtt > double(P_T_HIGH)) {
                neg_count = 0;
                rate *= 1.0 - beta * (1.0 - double(P_T_HIGH) / rtt);
            } else if (gradient <= 0) {
                neg_count++;
                rate += (neg_count >= P_HAI_THRESHOLD ? 5.0 : 1.0) * P_DELTA;
            } else {
                neg_count = 0;
                rate *= 1.0 - std::min(1.0, beta * gradient);
            }
        }
    }

    rate = std::clamp(double(rate), double(P_MIN_RATE), double(P_MAX_RATE));
    uet_set_variable_float(V_RATE, rate);
    uet_set_variable_float(V_GRADIENT, gradient);
    uet_set_variable_uint(V_PREV_RTT, prev_rtt);
    uet_set_variable_uint(V_LAST_UPDATE, last_update);
    uet_set_variable_uint(V_NEG_COUNT, neg_count);
    // A rate below one unit rounds up to 1: 0 is invalid.
    uet_set_send_rate(unsigned(std::max(1.0, std::round(double(rate)))));
}
