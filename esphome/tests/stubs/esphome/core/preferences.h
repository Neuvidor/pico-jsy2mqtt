#pragma once
#include <cstdint>
#include <cstring>
#include <map>
#include <vector>
namespace esphome {
inline std::map<uint32_t,std::vector<unsigned char>> flash, staged;
inline bool fail_sync=false;
struct ESPPreferenceObject {
 uint32_t key=0;
 template<class T> bool load(T *v){auto it=flash.find(key);if(it==flash.end()||it->second.size()!=sizeof(T))return false;memcpy(v,it->second.data(),sizeof(T));return true;}
 template<class T> bool save(T *v){auto a=reinterpret_cast<unsigned char*>(v);staged[key]={a,a+sizeof(T)};return true;}
};
struct Preferences {template<class T> ESPPreferenceObject make_preference(uint32_t key){return {key};}bool sync(){if(fail_sync)return false;for(auto &e:staged)flash[e.first]=e.second;staged.clear();return true;}};
inline Preferences prefs;inline Preferences *global_preferences=&prefs;
}
