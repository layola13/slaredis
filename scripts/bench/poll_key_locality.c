#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
typedef struct{uint8_t *data;uint64_t cap,len;} V;
extern void*sla__store_new(void),*sla__view_parse(V*,uint64_t);extern uint64_t sla__view_classify(V*,void*);
extern V*sla__view_exec(void*,uint64_t,V*,void*,int64_t,V*),*sa_vec_new(void);extern void sa_vec_free(V*),sa_mem_free(void*);
enum{KEYS=64,P=16,SPR=11};typedef struct{char bytes[128];V v;void*record;} Request;
typedef struct{uint8_t ids[P];char ans[P*SPR];} Wave;
static void ok(int c,const char*m){if(!c){fprintf(stderr,"%s\n",m);exit(3);}}
static uint64_t ns(void){struct timespec t;ok(!clock_gettime(CLOCK_THREAD_CPUTIME_ID,&t),"clock");return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
static void drop(void *p){void*refs;memcpy(&refs,(char*)p+8,8);sa_mem_free(refs);sa_mem_free(p);}
int main(int argc,char **argv){
 if(argc!=3)return 1;
 unsigned batches=(unsigned)atoi(argv[2]);ok(batches>0&&batches<=100000,"batch bound");
 enum{ONE,TWO,ROT,BURST,WIDE,SAME_END};int shape=-1;const char*labels[]={"one","two","rotate64","burst8","wide","same-end"};
 for(int i=0;i<6;i++)if(!strcmp(argv[1],labels[i]))shape=i;
 ok(shape>=0,"shape");void*s=sla__store_new();ok(s!=NULL,"store");
 Request requests[KEYS];Wave phases[32];char key[96],value[16],frame[192],answer[KEYS][16];
 for(unsigned k=0;k<KEYS;k++){
  int z=snprintf(key,sizeof(key),"key%08u",k);ok(z==11,"key");
  if(shape==WIDE||shape==SAME_END){int t=shape==WIDE?39:32;for(int m=z;m<t;m++)key[m]=(char)('A'+m%13);key[t]=0;}
  size_t h=strlen(key);snprintf(value,sizeof(value),"v%04u",k);int a=snprintf(answer[k],sizeof(answer[k]),"$5\r\n%s\r\n",value);ok(a==SPR,"answer");
  int n=snprintf(frame,sizeof(frame),"*3\r\n$3\r\nSET\r\n$%zu\r\n%s\r\n$5\r\n%s\r\n",h,key,value);ok(n>0&&(size_t)n<sizeof(frame),"seed frame");
  V v={(uint8_t*)frame,(uint64_t)n,(uint64_t)n};void*q=sla__view_parse(&v,0);ok(q&&sla__view_classify(&v,q)==2,"seed parse");
  V*out=sla__view_exec(s,2,&v,q,0,sa_vec_new());ok(out&&out->len==5&&!memcmp(out->data,"+OK\r\n",5),"seed");sa_vec_free(out);drop(q);
  Request *r=requests+k;n=snprintf(r->bytes,sizeof(r->bytes),"*2\r\n$3\r\nGET\r\n$%zu\r\n%s\r\n",h,key);ok(n>0&&(size_t)n<sizeof(r->bytes),"get wire");
  r->v=(V){(uint8_t*)r->bytes,(uint64_t)n,(uint64_t)n};r->record=sla__view_parse(&r->v,0);ok(r->record&&sla__view_classify(&r->v,r->record)==1,"get parse");
 }
 for(unsigned i=0;i<32;i++)for(unsigned j=0;j<P;j++){
   unsigned t=i*P+j,id=shape==ONE?0:shape==TWO?t%2:shape==BURST?((t/8)*31+7)%64:(t*31+7)%64;
   phases[i].ids[j]=(uint8_t)id;memcpy(phases[i].ans+SPR*j,answer[id],SPR);
 }
 uint64_t started=ns();
 for(unsigned b=0;b<batches;b++){Wave*w=&phases[b%32];V*out=sa_vec_new();ok(out!=NULL,"out");for(int i=0;i<P;i++){Request*r=&requests[w->ids[i]];out=sla__view_exec(s,1,&r->v,r->record,0,out);ok(out!=NULL,"exec");}
  ok(out->len==P*SPR&&!memcmp(out->data,w->ans,P*SPR),"all replies");sa_vec_free(out);
 }
 uint64_t elapsed=ns()-started;for(int k=0;k<KEYS;k++)drop(requests[k].record);
 printf("%s,%u,%.4f\n",labels[shape],batches*P,(double)elapsed/(batches*P));return 0;
}
