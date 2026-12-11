/* Measure the owned loopback poll server, with equal GET/INCR wire sizes.
 * Build with cc -O2 -std=c11 -Wall -Wextra -Werror poll_fixed_wave.c -o poll_fixed_wave.
 * No hostname option: all 50 persistent connections target 127.0.0.1 only. */
#define _POSIX_C_SOURCE 200809L
#include <arpa/inet.h>
#include <errno.h>
#include <inttypes.h>
#include <netinet/tcp.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

enum { LANES=50, MAXP=64, WARM=10, SEED=10000000, REPLY=11 };
static int fd[LANES], previous[LANES];
static unsigned char seen[LANES*MAXP];
static uint64_t send_calls, recv_calls, send_bytes, recv_bytes;
static void check(int ok,const char *s) { if(!ok){fprintf(stderr,"failed: %s (errno=%d)\n",s,errno);exit(2);} }
static int number(const char*s,int lo,int hi){char *end;errno=0;long x=strtol(s,&end,10);check(!errno && *s && !*end && x>=lo && x<=hi,"number");return (int)x;}
static uint64_t stamp(void){struct timespec t;check(clock_gettime(CLOCK_MONOTONIC,&t)==0,"clock");return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
static void wait_until(uint64_t t){struct timespec v={(time_t)(t/1000000000),(long)(t%1000000000)};int e;do{e=clock_nanosleep(CLOCK_MONOTONIC,TIMER_ABSTIME,&v,NULL);}while(e==EINTR);check(e==0,"sleep");}
static int cmp(const void*x,const void*y){uint64_t a=*(const uint64_t*)x,b=*(const uint64_t*)y;return (a>b)-(a<b);}
static uint64_t quant(const uint64_t *v,size_t n,size_t percent){return v[(n*percent+99)/100-1];}
static void sendbuf(int s,const char *p,size_t n){while(n){ssize_t k=send(s,p,n,MSG_NOSIGNAL);if(k<0&&errno==EINTR)continue;check(k>0,"send");p+=k;n-=(size_t)k;send_calls++;send_bytes+=(size_t)k;}}
static uint64_t wave(int inc,int depth,const char* req,size_t size,int base){
    char replies[REPLY*MAXP]; memset(seen,0,(size_t)(depth*LANES));
    for(int i=0;i<LANES;i++) sendbuf(fd[i],req,size);
    uint64_t finish=0;
    for(int i=0;i<LANES;i++){
        size_t have=0,want=(size_t)depth*REPLY;
        while(have<want){ssize_t k=recv(fd[i],replies+have,want-have,0);if(k<0&&errno==EINTR)continue;check(k>0,"recv");have+=(size_t)k;recv_calls++;recv_bytes+=(size_t)k;}
        if(i==LANES-1) finish=stamp();
        for(int j=0;j<depth;j++){
            char*p=replies+j*REPLY;
            if(!inc){check(!memcmp(p,"$5\r\nabcde\r\n",REPLY),"exact GET");continue;}
            check(p[0]==':' && p[9]=='\r' && p[10]=='\n',"integer framing");
            int x=0;for(int k=1;k<=8;k++){check(p[k]>='0'&&p[k]<='9',"integer digit");x=x*10+(p[k]-'0');}
            check(x>base && x<=base+LANES*depth && x>previous[i],"INCR range/order");
            check(seen[x-base-1]++==0,"unique INCR");previous[i]=x;
        }
    }
    return finish;
}
int main(int argc,char **argv){
    check(argc==6,"argc: port GET|INCR pipeline requests rate");
    int port=number(argv[1],1,65535),increment=!strcmp(argv[2],"INCR");check(increment||!strcmp(argv[2],"GET"),"verb");
    int p=number(argv[3],1,MAXP),n=number(argv[4],3200,8000000),rate=number(argv[5],10000,1000000);
    check(n%(LANES*p)==0,"whole waves");int nw=n/(LANES*p);
    const char *a="*2\r\n$4\r\nINCR\r\n$10\r\nbenchcount\r\n",*b="*2\r\n$3\r\nGET\r\n$11\r\nbenchkeypad\r\n";
    check(strlen(a)==strlen(b),"matched request bytes");const char*msg=increment?a:b;
    char req[64*MAXP];size_t unit=strlen(msg);check(unit<64,"request width");for(int j=0;j<p;j++)memcpy(req+j*unit,msg,unit);
    struct sockaddr_in dest={.sin_family=AF_INET,.sin_port=htons((uint16_t)port),.sin_addr={.s_addr=htonl(INADDR_LOOPBACK)}};
    for(int i=0;i<LANES;i++){
        int s=socket(AF_INET,SOCK_STREAM,0),on=1;check(s>=0,"socket");struct timeval timeout={3,0};
        check(setsockopt(s,IPPROTO_TCP,TCP_NODELAY,&on,sizeof(on))==0,"nodelay");
        check(setsockopt(s,SOL_SOCKET,SO_RCVTIMEO,&timeout,sizeof(timeout))==0,"recv timeout");
        check(setsockopt(s,SOL_SOCKET,SO_SNDTIMEO,&timeout,sizeof(timeout))==0,"send timeout");
        check(connect(s,(struct sockaddr*)&dest,sizeof(dest))==0,"connect");fd[i]=s;previous[i]=SEED;
    }
    int base=SEED;
    for(int j=0;j<WARM;j++){(void)wave(increment,p,req,unit*p,base);base+=LANES*p;}
    printf("READY\n");fflush(stdout);check(getchar()=='G',"start signal");
    uint64_t *lat=calloc((size_t)nw,sizeof(*lat)),*late=calloc((size_t)nw,sizeof(*late));check(lat&&late,"samples");
    send_calls=recv_calls=send_bytes=recv_bytes=0;
    uint64_t period=(uint64_t)LANES*p*1000000000/rate,start=stamp(),end=0;int misses=0,overruns=0;
    for(int j=0;j<nw;j++){
        uint64_t due=start+(uint64_t)j*LANES*p*1000000000/rate;if(j)wait_until(due);
        uint64_t issue=stamp();late[j]=issue>due?issue-due:0;
        end=wave(increment,p,req,unit*p,base);base+=LANES*p;lat[j]=end-issue;
        if(late[j]>period/4)misses++;
        if(end>due+period)overruns++;
    }
    uint64_t elapsed=end-start;qsort(lat,(size_t)nw,sizeof(*lat),cmp);qsort(late,(size_t)nw,sizeof(*late),cmp);
    check(send_bytes==(uint64_t)n*unit && recv_bytes==(uint64_t)n*REPLY,"total timed bytes");
    printf("{\"requests\":%d,\"waves\":%d,\"warm_requests\":%d,\"duration_ns\":%"PRIu64",\"request_B\":%zu,\"reply_B\":%d,\"send_calls\":%"PRIu64",\"recv_calls\":%"PRIu64",\"send_bytes\":%"PRIu64",\"recv_bytes\":%"PRIu64",\"wave_p50_ns\":%"PRIu64",\"wave_p99_ns\":%"PRIu64",\"lateness_p99_ns\":%"PRIu64",\"late_quarter\":%d,\"overruns\":%d}\n",n,nw,WARM*LANES*p,elapsed,unit,REPLY,send_calls,recv_calls,send_bytes,recv_bytes,quant(lat,nw,50),quant(lat,nw,99),quant(late,nw,99),misses,overruns);fflush(stdout);
    check(getchar()=='D',"done signal");for(int i=0;i<LANES;i++)close(fd[i]);free(lat);free(late);return 0;
}
