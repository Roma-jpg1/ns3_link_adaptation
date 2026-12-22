/*
 * SPDX-License-Identifier: GPL-2.0-only
 */

#include "simple-olla.h"
#include <cmath>
#include <algorithm>
#include "ns3/simulator.h"
#include "ns3/nstime.h"

namespace ns3
{

void HARQ_stats::start_fast_olla(){
    connectedAt = Simulator::Now();
    fast_started = true;
    A_dB = -10.0;
}

bool HARQ_stats::is_fast_started(){
    return fast_started;
}

int SelectMcs(ns3::Ptr<ns3::LteAmc> amc, int cqi, double offset)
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


void HARQ_stats::count_ACK(std::uint8_t mcs, int mode){

    ACK_count++;
    double step = step_ACK;

    if (mode == 1){
        ACK_streak = std::min(ACK_streak + 1, ACK_STREAK_MAX);
        NACK_streak = 0;
        step *= std::pow(alpha_up, ACK_streak);   
    } 

    if (mode == 2){

        
        if (Nokia_base_mcs < 0){
            return;
        }

        Nokia_C += Nokia_step_ACK;

        if (Nokia_C >= Nokia_C_max){
            int current_mcs = get_Nokia_mcs();
            if (current_mcs < 28){
                Nokia_mcs_offset = current_mcs + 1 - Nokia_base_mcs;
            }
            Nokia_C = 0;
        }

        return;
    }

    if (mode == 3){
        double t_s = (Simulator::Now() - connectedAt).GetSeconds();
        double delta_dB = 10.0 * std::exp(-std::log(10.0) * t_s / 0.3);
        double A_coef_dB = 1.0 + delta_dB;

        A_up_dB = A_coef_dB * target_BLER;
        A_dB += A_up_dB;
        A_dB = std::clamp(A_dB, -10.0, 20.0);
        return;
    }


    if (mcs<28){
        offset = offset - step;
    }


    }

void HARQ_stats::count_NACK(std::uint8_t mcs, int mode){

    NACK_count++;
    double step = step_NACK;

    if (mode == 1){
        NACK_streak = std::min(NACK_streak + 1, NACK_STREAK_MAX);
        ACK_streak = 0;
        step *= std::pow(alpha_down, NACK_streak);   
    } 

    if (mode ==2){
        if (Nokia_base_mcs < 0){
            return;
        }

        Nokia_C -= Nokia_step_NACK;

        if (Nokia_C <= Nokia_C_min){
            int current_mcs = get_Nokia_mcs();
            if (current_mcs > 0){
                Nokia_mcs_offset = current_mcs - 1 - Nokia_base_mcs;
            }
            Nokia_C = 0;
        }

        return;
    }

    if (mode ==3){
        double t_s = (Simulator::Now() - connectedAt).GetSeconds();
        double delta_dB = 10.0 * std::exp(-std::log(10.0) * t_s / 0.3);
        double A_coef_dB = 1.0 + delta_dB;
        A_down_dB = A_coef_dB * (1.0 - target_BLER);
        A_dB -= A_down_dB;
        A_dB = std::clamp(A_dB, -10.0, 20.0);
        return;
    }

    if (mcs>0){
        offset = offset + step;
    }
  
}

std::uint64_t HARQ_stats::get_ACK_count(){
    return ACK_count;
}

std::uint64_t HARQ_stats::get_NACK_count(){
    return NACK_count;
}


std::uint64_t HARQ_stats::get_ACK_streak(){
    return ACK_streak;
}


std::uint64_t HARQ_stats::get_NACK_streak(){
    return NACK_streak;
}


double HARQ_stats::get_NOLLA_offset(){
    return NOLLA_offset;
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

double HARQ_stats::get_A_dB(){
    return A_dB;
}


void HARQ_stats::set_ACK_count(std::uint64_t v){
    ACK_count = v;
}


void HARQ_stats::set_NACK_count(std::uint64_t v){
    NACK_count = v;
}


double HARQ_stats::get_step_NACK(){
    return step_NACK;
}


void HARQ_stats::set_step_NACK(double step){
    step_NACK = step;
    step_ACK = target_BLER * step_NACK / (1.0 - target_BLER);
}


double HARQ_stats::get_step_ACK(){
    return step_ACK;
}


double HARQ_stats::get_target_BLER(){
    return target_BLER;
}


void HARQ_stats::set_target_BLER(double tbler){
    target_BLER = tbler;
    step_ACK = target_BLER * step_NACK / (1.0 - target_BLER);
}


void HARQ_stats::set_NOLLA_offset(double offset){
    NOLLA_offset = offset;

}   


int HARQ_stats::get_Nokia_mcs(){
    if (Nokia_base_mcs < 0){
        return -1;
    }
    return std::clamp(Nokia_base_mcs + Nokia_mcs_offset, 0, 28);
}


void HARQ_stats::set_Nokia_base_mcs(int mcs){
    Nokia_base_mcs = mcs;
    Nokia_C = 0;
    if (mcs < 0){
        Nokia_mcs_offset = 0;
    }
}


}// namespace ns3
