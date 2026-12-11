/* Offline attribution only. Two original product object sets, a single caller,
   ordinary self-owned P16 frames, and independent choices for three stages.
   No service, socket, dispatch fallback, or deployable hybrid artifact. */
#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
typedef struct { uint8_t *data; uint64_t cap,len; } Vec;
typedef struct {
 void *(*store_new)(void);
 void *(*parse)(Vec *,uint64_t);
 uint64_t (*classify)(Vec *,void *);
 Vec *(*execute)(void *,uint64_t,Vec *,void *,int64_t,Vec *);
 Vec *(*new_vec)(void);
 void (*free_vec)(Vec *);
} Api;
#define DECL(p) extern void *p##sla__store_new(void), *p##sla__view_parse(Vec *,uint64_t); \
 extern uint64_t p##sla__view_classify(Vec *,void *); \
 extern Vec *p##sla__view_exec(void *,uint64_t,Vec *,void *,int64_t,Vec *), *p##sa_vec_new(void); \
 extern void p##sa_vec_free(Vec *)
DECL(sadiag_a_); DECL(sadiag_l_);
#define API(p) { p##sla__store_new,p##sla__view_parse,p##sla__view_classify,p##sla__view_exec,p##sa_vec_new,p##sa_vec_free }
static const Api abis[2]={API(sadiag_a_),API(sadiag_l_)};
/* The independent linked product caller already releases these exact two
   allocations through this native ABI. Preparation requires it be an import,
   not an implementation from either app object set. */
extern void sa_mem_free(void *);
static uint64_t word(void *p,size_t k){uint64_t n;memcpy(&n,(char*)p+k,8);return n;}
static void *ptr(void *p,size_t k){void *v;memcpy(&v,(char*)p+k,sizeof v);return v;}
static void drop(void *v){sa_mem_free(ptr(v,8));sa_mem_free(v);}
static uint64_t clock_ns(void){struct timespec t;if(clock_gettime(CLOCK_THREAD_CPUTIME_ID,&t))exit(20);return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
static void *parse(const Api *a,Vec *in,size_t off,size_t consumed,unsigned nrefs){
 void *v=a->parse(in,off);uint32_t state;
 if(!v)exit(21);
 memcpy(&state,v,4);
 if(state!=0 || !ptr(v,8) || word(v,136)!=nrefs || word(v,144)!=consumed || ((uint8_t*)v)[152]!=1)exit(22);
 return v;
}
/* Normal nominal preflight outside timing: ensure offsets/lengths describe
   exactly the expected slices, not merely compatible struct sizes. */
static void spans(Vec *in,void *v,const char *const *w,unsigned count){
 void *refs=ptr(v,8);
 for(unsigned j=0;j<count;j++){
  uint64_t pos=word(refs,16*j),len=word(refs,16*j+8);
  if(len!=strlen(w[j]) || pos>in->len || len>in->len-pos || memcmp(in->data+pos,w[j],len))exit(23);
 }
}
static void seed(const Api *p,const Api *c,const Api *e,void *s,const char *frame,const char *key,const char *val){
 const char *w[]={"SET",key,val};size_t n=strlen(frame);Vec v={(uint8_t*)frame,n,n};void *r=parse(p,&v,0,n,6);
 spans(&v,r,w,3);uint64_t op=c->classify(&v,r);
 if(op!=2)exit(24);
 Vec *out=e->execute(s,op,&v,r,0,e->new_vec());
 if(!out||out->len!=5||!out->data||memcmp(out->data,"+OK\r\n",5))exit(25);
 e->free_vec(out);drop(r);
}
enum { B=16, SIZE=640 };
typedef struct{size_t n;uint8_t data[B*24];} Answer;
int main(int argc,char **argv){
 if(argc!=4||strlen(argv[2])!=3)return 1;
 int ix[3];for(int i=0;i<3;i++){if(argv[2][i]!='A'&&argv[2][i]!='L')return 2;ix[i]=argv[2][i]=='L';}
 const Api *p=&abis[ix[0]],*c=&abis[ix[1]],*e=&abis[ix[2]];int incr=!strcmp(argv[1],"INCR");
 if(!incr&&strcmp(argv[1],"GET"))return 3;
 char *end=0;unsigned long batches=strtoul(argv[3],&end,10);if(!end||*end||!batches||batches>30000)return 4;
 const char *frame=incr?"*2\r\n$4\r\nINCR\r\n$10\r\nbenchcount\r\n":"*2\r\n$3\r\nGET\r\n$11\r\nbenchkeypad\r\n";
 const char *w[]={incr?"INCR":"GET",incr?"benchcount":"benchkeypad"};unsigned code=incr?3:1;size_t n=strlen(frame);
 uint8_t buf[SIZE];if(n!=31 || B*n>sizeof buf)return 5;for(unsigned j=0;j<B;j++)memcpy(buf+j*n,frame,n);Vec in={buf,B*n,B*n};
 /* Store and output vector creation, mutation, and vector destruction always
    stay with the chosen execute family; stores never cross implementations. */
 void *store=e->store_new();if(!store)return 6;
 seed(p,c,e,store,"*3\r\n$3\r\nSET\r\n$11\r\nbenchkeypad\r\n$5\r\nabcde\r\n","benchkeypad","abcde");
 if(incr)seed(p,c,e,store,"*3\r\n$3\r\nSET\r\n$10\r\nbenchcount\r\n$8\r\n10000000\r\n","benchcount","10000000");
 for(unsigned j=0;j<B;j++){void *v=parse(p,&in,j*n,n,4);spans(&in,v,w,2);if(c->classify(&in,v)!=code)return 7;drop(v);}
 Answer *expected=calloc(batches,sizeof *expected);if(!expected)return 8;
 for(unsigned long i=0;i<batches;i++)for(unsigned j=0;j<B;j++){Answer *a=&expected[i];
  if(incr){int z=snprintf((char*)a->data+a->n,sizeof a->data-a->n,":%lu\r\n",10000000UL+i*B+j+1);if(z<=0||(size_t)z>=sizeof a->data-a->n)return 9;a->n+=(size_t)z;}
  else {memcpy(a->data+a->n,"$5\r\nabcde\r\n",11);a->n+=11;}
 }
 uint64_t start=clock_ns(),sum=0;
 for(unsigned long i=0;i<batches;i++){
  Vec *out=e->new_vec();if(!out)return 10;
  for(unsigned j=0;j<B;j++){void *v=parse(p,&in,j*n,n,4);uint64_t op=c->classify(&in,v);if(op!=code)return 11;
   out=e->execute(store,op,&in,v,0,out);if(!out)return 12;drop(v);sum+=op;}
  Answer *a=&expected[i];if(out->len!=a->n||!out->data||memcmp(a->data,out->data,a->n))return 13;e->free_vec(out);
 }
 uint64_t elapsed=clock_ns()-start;
 if(sum!=batches*B*code)return 14;
 free(expected);
 /* One private store per fresh process, as in the existing product-object diagnostic. */
 printf("%s,%s,%lu,%.4f\n",argv[1],argv[2],B*batches,(double)elapsed/(B*batches));return 0;
}
