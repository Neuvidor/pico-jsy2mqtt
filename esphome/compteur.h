#pragma once
#include <cstdint>
#include <cstring>
#include <limits>
#include <string>
#include <cstdio>
#include <cmath>
#include <map>
// No hardware dependency in these helpers: host tests exercise the exact arithmetic.
namespace jsy {
inline bool u64(const std::string &s, uint64_t &v) {
  if (s.empty() || s.size()>20) return false;
  v=0; for(char c:s) { if(c<'0'||c>'9'||v>(UINT64_MAX-uint64_t(c-'0'))/10) return false; v=v*10+c-'0'; } return true;
}
inline bool token_ok(const std::string &s) { if(s.size()!=32) return false; for(char c:s) if(!((c>='0'&&c<='9')||(c>='a'&&c<='f'))) return false; return true; }
struct Record {
  uint64_t raw=0, revision=0;
  char token[33]={};
  uint8_t known=0;
  bool add(uint64_t delta) { if(delta>UINT64_MAX-raw || (known && delta && revision==UINT64_MAX)) return false; raw+=delta; if(known&&delta) ++revision; return true; }
  bool seed(uint64_t base,uint64_t rev,const std::string &t) {
    if(known || !token_ok(t) || base>UINT64_MAX-raw || (raw&&rev==UINT64_MAX)) return false;
    revision=rev+(raw!=0); raw+=base; memcpy(token,t.c_str(),33); known=1; return true;
  }
  // Same lineage, strictly increasing revision, even when the raw index drops.
  bool can_reset() const { return known && revision<UINT64_MAX; }
  bool reset() { if(!can_reset())return false; raw=0; ++revision; return true; }
  std::string revision_text() const { return std::to_string(revision)+":"+std::to_string(raw)+":"+token; }
};
// The first commissioning is an explicit one-shot; persist the latch BEFORE seeding.
template<class Mark,class Initialize>
inline bool commission_once(bool &done,Mark mark,Initialize initialize) {
  if(done||!mark())return false;
  done=true;
  return initialize();
}
struct Remote {
  std::string raw, rev;
  bool pair(uint64_t &count,uint64_t &number,std::string &token) const {
    auto a=rev.find(':'), b=a==std::string::npos?a:rev.find(':',a+1);
    uint64_t r=0; if(a==std::string::npos||b==std::string::npos||!u64(raw,count)||!u64(rev.substr(0,a),number)||!u64(rev.substr(a+1,b-a-1),r)||r!=count) return false;
    token=rev.substr(b+1); return token_ok(token);
  }
};
// Only compare a coherent pair. An older revision may have a larger count after reset.
inline bool remote_conflict(const Record &r,uint64_t count,uint64_t rev,const std::string &token) {
  return r.known && (token!=r.token || rev>r.revision || (rev==r.revision && count!=r.raw));
}
// Decimal inputs at 0.001 resolution; no floating point for indexes.
inline bool milli(std::string s,int64_t &out,bool signed_value=true) {
  if(s.empty()) return false; bool neg=s[0]=='-'; if(neg||s[0]=='+') {if(!signed_value)return false;s.erase(0,1);}
  auto p=s.find_first_of(".,"); std::string whole=s.substr(0,p), frac=p==std::string::npos?"":s.substr(p+1);
  uint64_t a,b=0; if(!u64(whole,a)||frac.size()>3||(!frac.empty()&&!u64(frac,b))||a>uint64_t(INT64_MAX)/1000-1)return false;
  for(size_t n=frac.size();n<3;++n)b*=10;
  out=int64_t(a*1000+b); if(neg)out=-out; return true;
}
inline bool rate(const std::string &factor,const std::string &from,const std::string &to,int64_t &r) {
  int64_t f; if(!milli(factor,f,false)||f<=0||f>9999999||from.empty()||to.empty())return false;
  if(from==to)r=f*1000;
  else if((from=="L"&&to=="m³")||(from=="Wh"&&to=="kWh"))r=f;
  else if((from=="m³"&&to=="L")||(from=="kWh"&&to=="Wh"))r=f*1000000;
  else return false; return true;
}
inline bool value(uint64_t count,int64_t rate,int64_t offset_milli,int64_t &raw,int64_t &corrected) {
  if(rate<=0||count>uint64_t(INT64_MAX/rate)||offset_milli>INT64_MAX/1000||offset_milli<INT64_MIN/1000)return false;
  raw=int64_t(count)*rate; int64_t off=offset_milli*1000;
  if(off>0&&raw>INT64_MAX-off)return false; corrected=raw+off; return corrected>=0;
}
inline std::string decimal(int64_t micro) {
  bool neg=micro<0; uint64_t v=neg?uint64_t(-(micro+1))+1:uint64_t(micro); char b[40];
  snprintf(b,sizeof b,"%s%llu.%06llu",neg?"-":"",(unsigned long long)(v/1000000),(unsigned long long)(v%1000000)); std::string s=b;
  while(s.size()&&s.back()=='0'&&s.size()-s.find('.')>4)s.pop_back(); return s;
}
inline uint32_t word(const uint8_t *d,unsigned i) {d+=4*i;return (uint32_t(d[0])<<24)|(uint32_t(d[1])<<16)|(uint32_t(d[2])<<8)|d[3];}
inline double reading(const uint8_t *d,unsigned ch,unsigned field,bool invert,bool negative) {
  unsigned n=8*ch; uint32_t signs=word(d,6); int sign=((signs>>(24-8*ch))&255)==1?-1:1; if(invert)sign=-sign;
  switch(field) {
    case 0:return round(word(d,n)/1000.0)/10;
    case 1:return round(word(d,n+1)/1000.0)/10;
    case 2:{double v=sign*double(word(d,n+2)/10000);return !negative&&v<0?0:v;}
    case 3:return round(word(d,n+(invert?5:3))/10.0)/1000;
    case 4:return round(word(d,n+4)/10.0)/100;
    default:return round(word(d,n+(invert?3:5))/10.0)/1000;
  }
}
}
#ifdef USE_ESP32
#include "esphome/core/preferences.h"
#include "esphome/components/mqtt/mqtt_client.h"
#include "esp_random.h"
namespace jsy {
struct Runtime {
  Record r; Remote remote; esphome::ESPPreferenceObject pref; uint32_t last=0;
  bool loaded=false, dirty=false, fault=false, conflict=false;
  void load(unsigned i) { pref=esphome::global_preferences->make_preference<Record>(0x4A535910+i); Record saved; if(pref.load(&saved)&&saved.known<=1&&(!saved.known||(saved.token[32]==0&&token_ok(saved.token))))r=saved; loaded=true; }
  bool save() { if(fault||!loaded)return false; if(!dirty)return true; if(!pref.save(&r)||!esphome::global_preferences->sync())return false; dirty=false; return true; }
  void add(uint32_t total) { if(!loaded||total<last){fault=true;return;} uint32_t delta=total-last;last=total;if(delta){if(!r.add(delta))fault=true;else dirty=true;} }
  bool seed(uint64_t count,uint64_t rev,const std::string &token) { if(fault||!loaded||!r.seed(count,rev,token))return false;dirty=true;return save(); }
  bool can_reset() const { return loaded&&!fault&&!conflict&&r.can_reset(); }
  bool reset() { if(!can_reset()||!save()||!r.reset())return false; dirty=true; return save(); }
  void reconcile() {
    uint64_t count,rev; std::string token;
    if(!remote.pair(count,rev,token))return;
    if(!r.known){seed(count,rev,token);return;}
    if(remote_conflict(r,count,rev,token))conflict=true;
  }
};
inline Runtime p[4];
inline std::string mqtt_root="JSY-MK-194G";
inline esphome::ESPPreferenceObject commission_pref;
inline bool commission_done=false;
inline void load_commission() {
  commission_pref=esphome::global_preferences->make_preference<uint32_t>(0x4A535920);
  uint32_t marker=0;
  commission_done=commission_pref.load(&marker)&&marker==0x4A534331;
}
inline bool mark_commission() {
  uint32_t marker=0x4A534331;
  return commission_pref.save(&marker)&&esphome::global_preferences->sync();
}
inline bool all_known() { for(auto &x:p)if(!x.r.known)return false; return true; }
inline std::map<std::string,std::string> sent;
inline uint32_t connected_at=0, last_frame=0;
inline bool frame_seen=false;
inline std::string new_token(){ char s[33];snprintf(s,sizeof s,"%08x%08x%08x%08x",(unsigned)esp_random(),(unsigned)esp_random(),(unsigned)esp_random(),(unsigned)esp_random());return s; }
inline bool commission() {
  if(commission_done)return false;
  for(auto &x:p)if(!x.loaded||x.fault||x.conflict||(!x.r.known&&(!x.remote.raw.empty()||!x.remote.rev.empty())))return false;
  return commission_once(commission_done,mark_commission,[](){
    bool ok=true;
    for(auto &x:p)if(!x.r.known&&!x.seed(0,0,new_token()))ok=false;
    return ok;
  });
}
inline bool send(esphome::mqtt::MQTTClientComponent *m,const std::string &key,const std::string &v,int qos=0){ if(!m->is_connected())return false;auto it=sent.find(key);if(it!=sent.end()&&it->second==v)return true; if(!m->publish(mqtt_root+"/"+key,v,qos,true))return false;sent[key]=v;return true; }
inline std::string fmt(double x,int n){char b[48];snprintf(b,sizeof b,"%.*f",n,x);return b;}
}
#endif