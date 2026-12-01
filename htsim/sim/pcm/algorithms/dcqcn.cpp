// -*- c-basic-offset: 4; indent-tabs-mode: nil -*-
//
// DCQCN (Zhu et al., SIGCOMM 2015), sender side: a send rate from ECN marks.
// - An ECN-marked ACK or NACK is a congestion notification (CNP), at most one
//   per P_CNP_INTERVAL: target = rate, rate *= 1 - alpha / 2.
// - Every P_UPDATE_PERIOD: alpha = (1 - g) * alpha + g * (1 if marked, else 0),
//   and a rate increase step: fast recovery (rate halfway to target) for
//   P_RECOVERY_THRESHOLD steps, then active increase (target += RAI), then
//   hyperactive increase (target += RHAI).
// Differs from the paper: the receiver's CNPs are replaced by ECN echoes, and
// rate increases use only the timer, not a byte counter.

#include "uet_pcm.h"

#include <algorithm>
#include <cmath>

PCM_ALGORITHM(dcqcn);
PCM_SIGNAL(T_ACK);
PCM_SIGNAL(S_ACK_ECN);
PCM_SIGNAL(T_NACK);
PCM_SIGNAL(S_NACK_ECN);
PCM_SIGNAL(S_NOW);
PCM_VARIABLE(V_ALPHA);
PCM_VARIABLE(V_RATE);
PCM_VARIABLE(V_TARGET_RATE);
PCM_VARIABLE(V_LAST_RATE_UPDATE);
PCM_VARIABLE(V_LAST_ALPHA_UPDATE);
PCM_VARIABLE(V_LAST_CNP);
PCM_VARIABLE(V_RECOVERY_STEPS);
PCM_VARIABLE(V_CONGESTION_SEEN);
PCM_VARIABLE(V_STARTED);
PCM_VARIABLE(V_HAS_CNP);
PCM_PARAMETER_FLOAT(P_LINE_RATE);
PCM_PARAMETER_FLOAT(P_G);
PCM_PARAMETER_UINT(P_UPDATE_PERIOD);
PCM_PARAMETER_UINT(P_CNP_INTERVAL);
PCM_PARAMETER_UINT(P_RECOVERY_THRESHOLD);
PCM_PARAMETER_FLOAT(P_RAI);
PCM_PARAMETER_FLOAT(P_RHAI);
PCM_PARAMETER_FLOAT(P_MIN_RATE);

PCM_HANDLER(dcqcn) {
    uet_trigmask_t fired = 0;
    uet_trigger_mask(&fired);
    const uet_uint_t now = uet_uint_t(std::max<uet_int_t>(0, uet_signal_get(S_NOW)));

    uet_float_t alpha, rate, target;
    uet_uint_t last_rate, last_alpha, last_cnp, steps, seen, started, has_cnp;
    uet_get_variable_float(V_ALPHA, &alpha);
    uet_get_variable_float(V_RATE, &rate);
    uet_get_variable_float(V_TARGET_RATE, &target);
    uet_get_variable_uint(V_LAST_RATE_UPDATE, &last_rate);
    uet_get_variable_uint(V_LAST_ALPHA_UPDATE, &last_alpha);
    uet_get_variable_uint(V_LAST_CNP, &last_cnp);
    uet_get_variable_uint(V_RECOVERY_STEPS, &steps);
    uet_get_variable_uint(V_CONGESTION_SEEN, &seen);
    uet_get_variable_uint(V_STARTED, &started);
    uet_get_variable_uint(V_HAS_CNP, &has_cnp);

    if (!started) {
        last_rate = last_alpha = now;
        started = 1;
    }
    const uet_uint_t period = std::max<uet_uint_t>(1, P_UPDATE_PERIOD);
    const double min_rate = std::clamp(double(P_MIN_RATE), 0.001, 1.0);

    const bool marked = ((fired & T_ACK) && uet_signal_get(S_ACK_ECN) != 0) ||
                        ((fired & T_NACK) && uet_signal_get(S_NACK_ECN) != 0);
    if (marked)
        seen = 1;

    if (now - last_alpha >= period) {
        alpha = std::clamp((1.0 - P_G) * alpha + P_G * (seen ? 1.0 : 0.0), 0.0, 1.0);
        seen = 0;
        last_alpha = now;
    }

    if (now - last_rate >= period) {
        steps++;
        const uet_uint_t f = std::max<uet_uint_t>(1, P_RECOVERY_THRESHOLD);
        if (steps > 2 * f)
            target = std::min(1.0, double(target) + P_RHAI);
        else if (steps > f)
            target = std::min(1.0, double(target) + P_RAI);
        rate = (target + rate) / 2.0;
        last_rate = now;
    }

    if (marked && (!has_cnp || now - last_cnp >= std::max<uet_uint_t>(1, P_CNP_INTERVAL))) {
        target = rate;
        rate *= 1.0 - alpha / 2.0;
        last_cnp = now;
        has_cnp = 1;
        steps = 0;
    }

    rate = std::clamp(double(rate), min_rate, 1.0);
    target = std::clamp(double(target), min_rate, 1.0);
    uet_set_variable_float(V_ALPHA, alpha);
    uet_set_variable_float(V_RATE, rate);
    uet_set_variable_float(V_TARGET_RATE, target);
    uet_set_variable_uint(V_LAST_RATE_UPDATE, last_rate);
    uet_set_variable_uint(V_LAST_ALPHA_UPDATE, last_alpha);
    uet_set_variable_uint(V_LAST_CNP, last_cnp);
    uet_set_variable_uint(V_RECOVERY_STEPS, steps);
    uet_set_variable_uint(V_CONGESTION_SEEN, seen);
    uet_set_variable_uint(V_STARTED, started);
    uet_set_variable_uint(V_HAS_CNP, has_cnp);
    // A rate below one unit rounds up to 1: 0 is invalid.
    uet_set_send_rate(unsigned(std::max(1.0, std::round(rate * P_LINE_RATE))));
}
