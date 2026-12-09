/*
 * SPDX-License-Identifier: GPL-2.0-only
 */

#ifndef SIMPLE_OLLA_H
#define SIMPLE_OLLA_H

#include "lte-amc.h"

#include <cstdint>

namespace ns3
{

int SelectMcs(Ptr<LteAmc> amc, int cqi, double offset);

class HARQ_stats{
    public:
        void count_ACK(std::uint8_t mcs);
        void count_NACK(std::uint8_t mcs);
        void set_ACK_count(std::uint64_t v);
        void set_NACK_count(std::uint64_t v);
    
        std::uint64_t get_ACK_count();
        std::uint64_t get_NACK_count();
        
        double get_BLER();
        double get_offset();
        double get_step_NACK();
        void set_step_NACK(double value);
        double get_step_ACK();
        double get_target_BLER();
        void set_target_BLER(double value);

    private:
        std::uint64_t ACK_count = 0;
        std::uint64_t NACK_count = 0;
        double offset = 0.0;
        double step_NACK = 0.1;
        double target_BLER = 0.1;
        double step_ACK = target_BLER * step_NACK / (1.0 - target_BLER);
};

} // namespace ns3

#endif // SIMPLE_OLLA_H
