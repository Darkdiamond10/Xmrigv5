#include "tweetnacl.h"
#include <stdint.h>

typedef uint32_t u32;

static u32 rotl32(u32 x, int n) {
    return (x << n) | (x >> (32 - n));
}

static u32 load32(const u8 *x) {
    u32 u = x[3];
    u = (u << 8) | x[2];
    u = (u << 8) | x[1];
    return (u << 8) | x[0];
}

static void store32(u8 *x, u32 u) {
    int i;
    for (i = 0; i < 4; i++) { x[i] = u; u >>= 8; }
}

#define QUARTERROUND(x, a, b, c, d) \
    x[a] += x[b]; x[d] = rotl32(x[d] ^ x[a], 16); \
    x[c] += x[d]; x[b] = rotl32(x[b] ^ x[c], 12); \
    x[a] += x[b]; x[d] = rotl32(x[d] ^ x[a], 8); \
    x[c] += x[d]; x[b] = rotl32(x[b] ^ x[c], 7);

int crypto_stream_chacha20_xor(u8 *c, const u8 *m, u64 b, const u8 *n, const u8 *k, u64 counter_start) {
    u32 state[16], x[16];
    u8 block[64];
    int i, j;
    u64 counter = counter_start;

    const char *sigma = "expand 32-byte k";
    u32 consts[4];
    for (i=0; i<4; i++) consts[i] = load32((const u8*)sigma + 4*i);

    // Initial State (DJB ChaCha20)
    // 0-3: Constants
    // 4-11: Key
    // 12-13: Counter
    // 14-15: Nonce (8 bytes)

    while (b > 0) {
        // Setup State
        for (i=0; i<4; i++) state[i] = consts[i];
        for (i=0; i<8; i++) state[4+i] = load32(k + 4*i);
        state[12] = (u32)(counter & 0xffffffff);
        state[13] = (u32)((counter >> 32) & 0xffffffff);
        state[14] = load32(n);
        state[15] = load32(n + 4);

        for (i=0; i<16; i++) x[i] = state[i];

        for (i=0; i<10; i++) {
            QUARTERROUND(x, 0, 4, 8, 12)
            QUARTERROUND(x, 1, 5, 9, 13)
            QUARTERROUND(x, 2, 6, 10, 14)
            QUARTERROUND(x, 3, 7, 11, 15)
            QUARTERROUND(x, 0, 5, 10, 15)
            QUARTERROUND(x, 1, 6, 11, 12)
            QUARTERROUND(x, 2, 7, 8, 13)
            QUARTERROUND(x, 3, 4, 9, 14)
        }

        for (i=0; i<16; i++) {
            u32 val = x[i] + state[i];
            store32(block + 4*i, val);
        }

        u64 bytes_to_xor = (b < 64) ? b : 64;
        for (i=0; i<bytes_to_xor; i++) {
            c[i] = m ? (m[i] ^ block[i]) : block[i];
        }

        b -= bytes_to_xor;
        if (m) m += bytes_to_xor;
        c += bytes_to_xor;
        counter++;
    }
    return 0;
}

// X25519 Implementation (Minimal, derived from TweetNaCl logic but kept compact)
// I'll re-paste the X25519 parts from the previous attempt since that logic was fine for X25519.
// Actually, to be safe, I'll use the 'ref10' logic simplified or just the same 'tweetnacl' Scalarmult I had.
// The previous one I pasted was mostly correct for Scalarmult.

static const u64 _121665[16]={0xDB41,1};

static void car25519(u64 *o) {
  int i; u64 c;
  for (i=0;i<16;i++) {
    o[i]+=65536; c=o[i]>>16;
    o[(i+1)%16]+=c-1+((i==15)?38:0);
    o[i]-=c<<16;
  }
}

static void sel25519(u64 *p,u64 *q,int b) {
  u64 t,c=~(b-1); int i;
  for (i=0;i<16;i++) { t=c&(p[i]^q[i]); p[i]^=t; q[i]^=t; }
}

static void pack25519(u8 *o,const u64 *n) {
  int i,j,b; u64 m[16],t[16];
  for(i=0;i<16;i++) t[i]=n[i];
  car25519(t); car25519(t); car25519(t);
  for(j=0;j<2;j++) {
    m[0]=t[0]-0xffed;
    for(i=1;i<15;i++) { m[i]=t[i]-0xffff-((m[i-1]>>16)&1); m[i-1]&=0xffff; }
    m[15]=t[15]-0x7fff-((m[14]>>16)&1);
    b=(m[15]>>16)&1; m[14]&=0xffff;
    sel25519(t,m,1-b);
  }
  for(i=0;i<16;i++) { o[2*i]=t[i]&0xff; o[2*i+1]=t[i]>>8; }
}

static void unpack25519(u64 *o,const u8 *n) {
  int i; for(i=0;i<16;i++) o[i]=n[2*i]+((u64)n[2*i+1]<<8);
  o[15]&=0x7fff;
}

static void A(u64 *o,const u64 *a,const u64 *b) { int i; for(i=0;i<16;i++) o[i]=a[i]+b[i]; }
static void Z(u64 *o,const u64 *a,const u64 *b) { int i; for(i=0;i<16;i++) o[i]=a[i]-b[i]; }
static void M(u64 *o,const u64 *a,const u64 *b) {
  u64 t[31]; int i,j;
  for(i=0;i<31;i++) t[i]=0;
  for(i=0;i<16;i++) for(j=0;j<16;j++) t[i+j]+=a[i]*b[j];
  for(i=0;i<15;i++) t[i]+=38*t[i+16];
  for(i=0;i<16;i++) o[i]=t[i];
  car25519(o); car25519(o);
}
static void S(u64 *o,const u64 *a) { M(o,a,a); }
static void inv25519(u64 *o,const u64 *i) {
  u64 c[16]; int a;
  for(a=0;a<16;a++) c[a]=i[a];
  for(a=253;a>=0;a--) { S(c,c); if(a!=2&&a!=4) M(c,c,i); }
  for(a=0;a<16;a++) o[a]=c[a];
}

int crypto_scalarmult(u8 *q,const u8 *n,const u8 *p) {
  u8 z[32]; u64 x[80],r,i;
  u64 a[16],b[16],c[16],d[16],e[16],f[16];
  for(i=0;i<31;i++) z[i]=n[i];
  z[31]=(n[31]&127)|64; z[0]&=248;
  unpack25519(x,p);
  for(i=0;i<16;i++) { b[i]=x[i]; d[i]=a[i]=c[i]=0; }
  a[0]=d[0]=1;
  for(i=254;i>=0;--i) {
    r=(z[i>>3]>>(i&7))&1;
    sel25519(a,b,r); sel25519(c,d,r);
    A(e,a,c); Z(a,a,c); A(c,b,d); Z(b,b,d);
    S(d,e); S(f,a); M(a,c,a); M(c,b,e);
    A(e,a,c); Z(a,a,c); S(b,a); Z(c,d,f);
    M(a,c,_121665); A(a,a,d); M(c,c,a); M(a,d,f);
    M(d,b,x); S(b,e);
    sel25519(a,b,r); sel25519(c,d,r);
  }
  for(i=0;i<16;i++) { x[i+16]=a[i]; x[i+32]=c[i]; x[i+48]=b[i]; x[i+64]=d[i]; }
  inv25519(x+32,x+32); M(x+16,x+16,x+32);
  pack25519(q,x+16);
  return 0;
}
