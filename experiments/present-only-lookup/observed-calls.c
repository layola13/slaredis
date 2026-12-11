#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef struct{uint8_t*data;uint64_t cap,len;} V;
extern void *sla__store_new(void),*sla__view_parse(V*,uint64_t);
extern uint64_t sla__view_classify(V*,void*),sla__store_sweep(void*,int64_t);extern void sla__entry_tombstone(void*,uint64_t);
extern V*sla__view_exec(void*,uint64_t,V*,void*,int64_t,V*),*sa_vec_new(void);extern void sa_vec_free(V*),sa_mem_free(void*);
extern uint64_t observed_hash,observed_lookup,observed_eq;
static void insist(int ok,const char*s){if(!ok){fprintf(stderr,"fixture failed: %s\n",s);exit(2);}}
static void *ptr(void*s,size_t k){void*x;memcpy(&x,(char*)s+k,sizeof(x));return x;}
static void regular(void *s,const char*cmd,const char*k,const char*val,const char*expected){
 char w[512];int n=val?snprintf(w,sizeof(w),"*3\r\n$%zu\r\n%s\r\n$%zu\r\n%s\r\n$%zu\r\n%s\r\n",strlen(cmd),cmd,strlen(k),k,strlen(val),val)
 :snprintf(w,sizeof(w),"*2\r\n$%zu\r\n%s\r\n$%zu\r\n%s\r\n",strlen(cmd),cmd,strlen(k),k);
 insist(n>0 && n<(int)sizeof(w),"frame length");V input={(uint8_t*)w,(uint64_t)n,(uint64_t)n};void*q=sla__view_parse(&input,0);insist(q!=0,"parse");uint64_t id=sla__view_classify(&input,q);
 insist(id>=1&&id<=4,"classification");V*out=sla__view_exec(s,id,&input,q,0,sa_vec_new());insist(out&&out->len==strlen(expected)&&!memcmp(out->data,expected,out->len),"complete reply");
 sa_vec_free(out);sa_mem_free(ptr(q,8));sa_mem_free(q);
}
static void count(const char*str,int candidate,uint64_t n,uint64_t h,uint64_t heap,uint64_t eq){
 printf("%s,%s,n=%"PRIu64",hash=%"PRIu64",free-heap=%"PRIu64",equality=%"PRIu64"\n",candidate?"candidate":"original",str,n,observed_hash,observed_lookup,observed_eq);
 insist(observed_hash==h && observed_lookup==heap && observed_eq==eq,"real calls/complete lookup");
}
int main(int argc,char**argv){
 insist(argc==2,"candidate flag");int candidate=atoi(argv[1]);char keys[32][80];
 for(int shape=0;shape<5;shape++){
  int distinct=shape==1?2:shape==2?32:1;void*s=sla__store_new();insist(s!=0,"store");
  for(int k=0;k<distinct;k++){snprintf(keys[k],sizeof(keys[k]),"owned-key-%03d",k);if(shape==3){for(size_t i=strlen(keys[k]);i<33;i++)keys[k][i]='X';keys[k][33]=0;}
   regular(s,"SET",keys[k],"10","+OK\r\n");}
  regular(s,"GET",keys[distinct-1],NULL,"$2\r\n10\r\n");observed_hash=observed_lookup=observed_eq=0;
  for(int i=0;i<4096;i++){char e[48];snprintf(e,sizeof(e),":%d\r\n",11+i);regular(s,shape==4?"INCR":"GET",keys[i%distinct],NULL,shape==4?e:"$2\r\n10\r\n");}
  const char*labels[]={"one-short-GET","two-short-rotate-GET","32-short-rotate-GET","one-long-GET","one-short-INCR"};
  count(labels[shape],candidate,4096,4096,candidate?0:4096,4096);
 }
 void*s=sla__store_new();char key[64];for(int i=0;i<160;i++){snprintf(key,sizeof(key),"room-%04d",i);regular(s,"SET",key,"77","+OK\r\n");}
 for(int i=0;i<112;i++)sla__entry_tombstone(s,(uint64_t)i);
 regular(s,"GET","room-0159",NULL,"$2\r\n77\r\n");regular(s,"GET","room-0159",NULL,"$2\r\n77\r\n");
 V*entries=ptr(s,0);insist(entries && entries->len==160,"before real compact");
 insist(sla__store_sweep(s,0)==0,"sweep live entries");entries=ptr(s,0);insist(entries&&entries->len==48,"real compact renumbered rows");
 observed_hash=observed_lookup=observed_eq=0;regular(s,"GET","room-0159",NULL,"$2\r\n77\r\n");regular(s,"GET","room-0159",NULL,"$2\r\n77\r\n");count("post-compaction-lookup",candidate,2,2,candidate?0:2,2);
 for(int i=0;i<160;i++){snprintf(key,sizeof(key),"room-%04d",i);regular(s,"GET",key,NULL,i<112?"$-1\r\n":"$2\r\n77\r\n");}
 void*t=sla__store_new();regular(t,"SET","old0","1","+OK\r\n");regular(t,"SET","old1","2","+OK\r\n");sla__entry_tombstone(t,0);
 observed_hash=observed_lookup=observed_eq=0;regular(t,"GET","absent",NULL,"$-1\r\n");count("legitimate-missing-GET",candidate,1,1,candidate?0:1,0);
 observed_hash=observed_lookup=observed_eq=0;regular(t,"SET","new0","3","+OK\r\n");count("new-SET-needs-heap",candidate,1,1,1,0);
 V*vr=ptr(t,0);insist(vr&&vr->len==2,"reused old numeric slot");regular(t,"GET","old0",NULL,"$-1\r\n");regular(t,"GET","new0",NULL,"$1\r\n3\r\n");
 observed_hash=observed_lookup=observed_eq=0;regular(t,"INCR","newcounter",NULL,":1\r\n");count("new-INCR-needs-heap",candidate,1,1,1,0);
 return 0;
}
