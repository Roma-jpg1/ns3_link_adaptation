/*
 * SPDX-License-Identifier: GPL-2.0-only
 */

#include "simple-olla.h"
#include <cmath>
#include <algorithm>

namespace ns3
{

int
SelectMcs(ns3::Ptr<ns3::LteAmc> amc, int cqi, double offset)
{
    if (cqi == 0)
    {
        return amc->GetMcsFromCqi(cqi);
    }

    double s = amc->GetSpectralEfficiencyFromCqi(cqi);

    double corr_s = s - offset;
    corr_s = std::max(0.0, corr_s);
    double corrected_eff = std::nextafter(corr_s,INFINITY);
    return amc->GetMcsFromCqi(amc->GetCqiFromSpectralEfficiency(corrected_eff));
}

void HARQ_stats::count_ACK(std::uint8_t mcs){
    if (mcs<28){
        offset = offset - step_ACK;

    }
    ACK_count++;}

void HARQ_stats::count_NACK(std::uint8_t mcs){
    if (mcs>0){
        offset = offset + step_NACK;
    }
    NACK_count++;
}

std::uint64_t HARQ_stats::get_ACK_count(){
    return ACK_count;
}

std::uint64_t HARQ_stats::get_NACK_count(){
    return NACK_count;
}

double HARQ_stats::get_BLER(){
    if (ACK_count + NACK_count == 0){
        return 0;
    }
    return (double)NACK_count / (double)(ACK_count + NACK_count);
}

double HARQ_stats::get_offset(){
    return offset;
}

void HARQ_stats::set_ACK_count(std::uint64_t v){
    ACK_count = v;
}

void HARQ_stats::set_NACK_count(std::uint64_t v){
    NACK_count = v;
}


} // namespace ns3
