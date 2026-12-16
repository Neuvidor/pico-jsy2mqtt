#define USE_ESP32
#include "compteur.h"
#include <cassert>
#include <iostream>
int main(){using namespace jsy;using namespace esphome;
const std::string t="0123456789abcdef0123456789abcdef";
Runtime a;a.load(0);assert(a.seed(250,20,t));a.add(9);assert(a.save());auto old=a.r;assert(a.reset());assert(a.r.raw==0&&a.r.revision==old.revision+1&&a.last==9);assert(std::string(a.r.token)==t);
// Old retained pair may have a larger count; never flag it as a conflict or restore it.
a.remote={std::to_string(old.raw),old.revision_text()};a.reconcile();assert(!a.conflict&&a.r.raw==0);
a.add(10);assert(a.r.raw==1&&a.save());Runtime b;b.load(0);b.remote=a.remote;b.reconcile();assert(b.r.raw==1&&!b.conflict);b.add(2);assert(b.r.raw==3);
// Mixed pair: ignored until both parts match; future revision or different writer is a conflict.
b.remote={"999",old.revision_text()};b.reconcile();assert(!b.conflict);
assert(remote_conflict(b.r,0,b.r.revision+1,t));assert(remote_conflict(b.r,0,b.r.revision,t));assert(remote_conflict(b.r,0,0,"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"));
// Unknown channel and revision overflow cannot be reset.
Runtime c;c.load(1);assert(!c.reset());assert(c.seed(0,0,t));c.r.revision=UINT64_MAX;assert(!c.reset());
// Storage failure is reported; no durable success until the next successful save.
Runtime d;d.load(2);assert(d.seed(50,5,t));fail_sync=true;assert(!d.reset()&&d.dirty);Runtime e;e.load(2);assert(e.r.raw==50);fail_sync=false;assert(d.save());Runtime f;f.load(2);assert(f.r.raw==0&&f.r.revision==6);
// Four independent records, including disabled channels (no enable flag in storage).
for(unsigned i=0;i<4;i++){Runtime q;q.load(i+10);assert(q.seed(100+i,1,t));assert(q.reset());q.add(1);assert(q.save());Runtime z;z.load(i+10);assert(z.r.raw==1&&z.r.revision==3);}
std::cout<<"OK: reset, stale/mixed MQTT, restart, next pulse, unknown, overflow, storage failure, four channels\n";}
