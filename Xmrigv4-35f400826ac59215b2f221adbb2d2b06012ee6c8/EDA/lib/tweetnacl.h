#ifndef TWEETNACL_H
#define TWEETNACL_H

typedef unsigned char u8;
typedef unsigned long long u64;

int crypto_scalarmult(u8 *q, const u8 *n, const u8 *p);
int crypto_stream_chacha20_xor(u8 *c, const u8 *m, u64 b, const u8 *n, const u8 *k, u64 counter_start);

#endif
