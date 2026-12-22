/*
 * SPDX-License-Identifier: GPL-2.0-only
 */

#ifndef SIMPLE_OLLA_H
#define SIMPLE_OLLA_H

#include "lte-amc.h"
#include "ns3/nstime.h"

#include <cstdint>

namespace ns3
{

int SelectMcs(Ptr<LteAmc> amc, int cqi, double offset);

class HARQ_stats{
    public:
        void start_fast_olla();
        bool is_fast_started();
        void count_ACK(std::uint8_t mcs, int mode);
        void count_NACK(std::uint8_t mcs, int mode);
        void set_ACK_count(std::uint64_t v);
        void set_NACK_count(std::uint64_t v);
    
        std::uint64_t get_ACK_count();
        std::uint64_t get_NACK_count();
        std::uint64_t get_ACK_streak();
        std::uint64_t get_NACK_streak();
        double get_NOLLA_offset();
        void set_NOLLA_offset(double offset);
        
        double get_BLER();
        double get_offset();
        double get_A_dB();
        double get_step_NACK();
        void set_step_NACK(double value);
        double get_step_ACK();
        double get_target_BLER();
        void set_target_BLER(double value);

        int get_Nokia_mcs();
        void set_Nokia_base_mcs(int mcs);

    private:
        std::uint64_t ACK_count = 0;//SOLLA
        std::uint64_t NACK_count = 0;
        double offset = 0.0;
        double step_NACK = 0.1;
        double target_BLER = 0.1;
        double step_ACK = target_BLER * step_NACK / (1.0 - target_BLER);


        double NOLLA_offset = 0.0; //NOLLA
        std::uint64_t ACK_streak = 0;
        std::uint64_t NACK_streak = 0;
        std::uint64_t ACK_STREAK_MAX = 4;
        std::uint64_t NACK_STREAK_MAX = 4;
        double alpha_up = 0.92;
        double alpha_down = 0.77;


       int Nokia_step_ACK = 2;
       int Nokia_step_NACK = 18;
       int Nokia_C_min = -50;
       int Nokia_C_max = 50;
       
       int Nokia_base_mcs = -1;
       int Nokia_mcs_offset = 0;
       int Nokia_C = 0;

       double A_dB = -10.0;
       double A_up_dB = 0.1;
       double A_down_dB = 0.9;
       Time connectedAt;
       bool fast_started = false;
    };
} // namespace ns3

#endif // SIMPLE_OLLA_H
