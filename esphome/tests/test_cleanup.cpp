#include <cassert>
#include <string>
bool git_blob_cleanup_105=false; int calls=0; bool accepted=false;
#define id(x) x
namespace jsy { bool send(int m,const std::string &key,const std::string &value,int qos){++calls; assert(key=="system/git_blob"&&value.empty()&&qos==1);return accepted;} }
void tick(){int m=0; if(!id(git_blob_cleanup_105) && jsy::send(m,"system/git_blob","",1)) id(git_blob_cleanup_105)=true; }
int main(){tick();assert(!git_blob_cleanup_105&&calls==1);accepted=true;tick();assert(git_blob_cleanup_105&&calls==2);tick();assert(calls==2);}
