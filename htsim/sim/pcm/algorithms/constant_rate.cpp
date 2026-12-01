// -*- c-basic-offset: 4; indent-tabs-mode: nil -*-
//
// A fixed send rate, P_RATE, for testing pacing; the window is left as is.
// Set on every packet sent or ACKed, so only the first packet is unpaced.

#include "uet_pcm.h"

PCM_ALGORITHM(constant_rate);
PCM_SIGNAL(T_ACK);
PCM_SIGNAL(T_REQ);
PCM_PARAMETER_UINT(P_RATE);

PCM_HANDLER(constant_rate) {
    uet_set_send_rate(unsigned(uet_uint_t(P_RATE)));
}
