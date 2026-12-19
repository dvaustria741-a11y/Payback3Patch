/* LZMA-alone decoder without the lc+lp<=4 limit (the game ships lc=5 lp=1 pb=1 streams that liblzma refuses).
   usage: lzd <in.lzma> <out.bin>   in = props(1) dict(4) size(8) stream; size must be known. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
typedef uint16_t P;
static const uint8_t*in; static size_t ip,ilen; static uint32_t rng,code;
static inline uint32_t nb(){return ip<ilen?in[ip++]:0;}
static inline int bit(P*p){uint32_t b=(rng>>11)*(*p);int r;
 if(code<b){rng=b;*p+=(2048-*p)>>5;r=0;}else{rng-=b;code-=b;*p-=*p>>5;r=1;}
 if(rng<(1u<<24)){rng<<=8;code=(code<<8)|nb();}return r;}
static int tree(P*p,int n){int m=1;for(int i=0;i<n;i++)m=(m<<1)|bit(p+m);return m-(1<<n);}
static int rtree(P*p,int n){int m=1,s=0;for(int i=0;i<n;i++){int b=bit(p+m);m=(m<<1)|b;s|=b<<i;}return s;}
static int direct(int n){int r=0;for(int i=0;i<n;i++){rng>>=1;uint32_t t=(code-rng)>>31;code-=rng&(t-1);r=(r<<1)|(1-t);if(rng<(1u<<24)){rng<<=8;code=(code<<8)|nb();}}return r;}
int main(int argc,char**argv){
 FILE*f=fopen(argv[1],"rb");fseek(f,0,SEEK_END);long n=ftell(f);fseek(f,0,SEEK_SET);
 uint8_t*buf=malloc(n);fread(buf,1,n,f);fclose(f);
 int pr=buf[0];int lc=pr%9;pr/=9;int lp=pr%5;int pb=pr/5;
 uint64_t usz=0;for(int i=0;i<8;i++)usz|=(uint64_t)buf[5+i]<<(8*i);
 in=buf+13;ilen=n-13;ip=0;
 uint8_t*out=malloc(usz);size_t op=0;
 size_t nlit=0x300<<(lc+lp);P*lit=malloc(nlit*2);for(size_t i=0;i<nlit;i++)lit[i]=1024;
 P isM[12<<4],isR[12],isRG0[12],isRG1[12],isRG2[12],isRep0L[12<<4];
 P pS[4][64],pSp[115],al[16];
 for(int i=0;i<192;i++)isM[i]=1024;for(int i=0;i<12;i++)isR[i]=isRG0[i]=isRG1[i]=isRG2[i]=1024;
 for(int i=0;i<192;i++)isRep0L[i]=1024;
 for(int i=0;i<4;i++)for(int j=0;j<64;j++)pS[i][j]=1024;for(int i=0;i<115;i++)pSp[i]=1024;for(int i=0;i<16;i++)al[i]=1024;
 P rLenCh[2],rLenCh2[2],rLow[2][16][8],rMid[2][16][8],rHigh[2][256];
 // len decoders: index 0 = match, 1 = rep
 for(int k=0;k<2;k++){rLenCh[k]=rLenCh2[k]=1024;for(int i=0;i<16;i++)for(int j=0;j<8;j++){rLow[k][i][j]=rMid[k][i][j]=1024;}for(int i=0;i<256;i++)rHigh[k][i]=1024;}
 rng=0xFFFFFFFF;code=0;nb();for(int i=0;i<4;i++)code=(code<<8)|nb();
 uint32_t r0=0,r1=0,r2=0,r3=0;int st=0;uint32_t pmask=(1<<pb)-1,lmask=(1<<lp)-1;
 while(op<usz){
  uint32_t ps=op&pmask;
  if(!bit(&isM[(st<<4)+ps])){
   uint32_t prev=op?out[op-1]:0;
   P*pl=lit+0x300*((((op&lmask)<<lc)+(prev>>(8-lc))));
   int sym=1;
   if(st>=7){int mb=out[op-r0-1];
    do{int mbit=(mb>>7)&1;mb<<=1;int b=bit(pl+((1+mbit)<<8)+sym);sym=(sym<<1)|b;if(mbit!=b)break;}while(sym<0x100);}
   while(sym<0x100)sym=(sym<<1)|bit(pl+sym);
   out[op++]=sym&0xff; st=st<4?0:(st<10?st-3:st-6);continue;}
  int len;
  if(bit(&isR[st])){
   if(!bit(&isRG0[st])){ if(!bit(&isRep0L[(st<<4)+ps])){st=st<7?9:11;out[op]=out[op-r0-1];op++;continue;} }
   else{uint32_t d;if(!bit(&isRG1[st]))d=r1;else{if(!bit(&isRG2[st]))d=r2;else{d=r3;r3=r2;}r2=r1;}r1=r0;r0=d;}
   int k=1; if(!bit(&rLenCh[k]))len=tree(rLow[k][ps],3);else if(!bit(&rLenCh2[k]))len=8+tree(rMid[k][ps],3);else len=16+tree(rHigh[k],8);
   st=st<7?8:11;
  }else{
   r3=r2;r2=r1;r1=r0;int k=0;
   if(!bit(&rLenCh[k]))len=tree(rLow[k][ps],3);else if(!bit(&rLenCh2[k]))len=8+tree(rMid[k][ps],3);else len=16+tree(rHigh[k],8);
   st=st<7?7:10;
   int ls=len<4?len:3;int slot=tree(pS[ls],6);
   if(slot<4)r0=slot;else{int nd=(slot>>1)-1;uint32_t d=(2|(slot&1))<<nd;
    if(slot<14)d+=rtree(pSp+d-slot,nd);else{d+=direct(nd-4)<<4;d+=rtree(al,4);}
    r0=d; if(r0==0xFFFFFFFF)break;}
  }
  len+=2;
  for(int i=0;i<len&&op<usz;i++){out[op]=out[op-r0-1];op++;}
 }
 fprintf(stderr,"decoded %zu of %llu\n",op,(unsigned long long)usz);
 f=fopen(argv[2],"wb");fwrite(out,1,op,f);fclose(f);return op==usz?0:1;}
