#pragma once
#include <string>
namespace esphome::mqtt {struct MQTTClientComponent {bool is_connected(){return true;}bool publish(const std::string&,const std::string&,int,bool){return true;}};}
