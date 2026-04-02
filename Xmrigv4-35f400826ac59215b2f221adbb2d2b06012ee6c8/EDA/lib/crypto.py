import struct
import os

# --- X25519 (Curve25519) ---
P = 2**255 - 19
# a24 = (A + 2) / 4 = (486662 + 2) / 4 = 121666
A24 = 121666

def inv(x):
    return pow(x, P - 2, P)

def montgomery_ladder(k, u):
    """
    Compute k * u on Curve25519 using the Montgomery ladder.
    Uses the standard differential addition and doubling formulas
    that require only the x-coordinate (projective: X/Z).
    """
    x_1 = u          # The base point x-coordinate (affine), used in differential addition
    x_2, z_2 = 1, 0  # R0 = point at infinity (neutral element)
    x_3, z_3 = u, 1  # R1 = base point

    for i in reversed(range(255)):
        bit = (k >> i) & 1

        # Constant-time conditional swap (conceptual; Python int ops aren't truly CT)
        if bit:
            x_2, x_3 = x_3, x_2
            z_2, z_3 = z_3, z_2

        # --- Combined doubling (R0) and differential addition (R1 = R0 + R1) ---
        # All formulas from RFC 7748 / djb's curve25519 paper
        A_  = (x_2 + z_2) % P
        AA  = (A_ * A_) % P
        B_  = (x_2 - z_2) % P
        BB  = (B_ * B_) % P
        E   = (AA - BB) % P
        C_  = (x_3 + z_3) % P
        D_  = (x_3 - z_3) % P
        DA  = (D_ * A_) % P
        CB  = (C_ * B_) % P

        # Differential Addition: R1 = R0 + R1 (with base point x_1 as the difference)
        x_3 = pow(DA + CB, 2, P)
        z_3 = (x_1 * pow(DA - CB, 2, P)) % P

        # Doubling: R0 = 2 * R0
        x_2 = (AA * BB) % P
        z_2 = (E * (AA + A24 * E)) % P

        # Swap back
        if bit:
            x_2, x_3 = x_3, x_2
            z_2, z_3 = z_3, z_2

    return x_2 * inv(z_2) % P

def clamp(k):
    k &= ~7                    # Clear lowest 3 bits
    k &= ~(128 << 8 * 31)      # Clear bit 255
    k |= 64 << 8 * 31          # Set bit 254
    return k

def scalar_mult(n, p):
    """Compute n * p on Curve25519.  n = scalar (32 bytes), p = point (32 bytes)."""
    n_int = int.from_bytes(n, 'little')
    n_clamped = clamp(n_int)
    p_int = int.from_bytes(p, 'little')
    r = montgomery_ladder(n_clamped, p_int)
    return r.to_bytes(32, 'little')

def generate_keypair():
    private = os.urandom(32)
    public = scalar_mult(private, b'\x09' + b'\x00' * 31)
    return private, public

# --- ChaCha20 (8-byte Nonce, 8-byte Counter — DJB / TweetNaCl style) ---
def rotl(x, n):
    return ((x << n) & 0xffffffff) | (x >> (32 - n))

def quarter_round(x, a, b, c, d):
    x[a] = (x[a] + x[b]) & 0xffffffff; x[d] = rotl(x[d] ^ x[a], 16)
    x[c] = (x[c] + x[d]) & 0xffffffff; x[b] = rotl(x[b] ^ x[c], 12)
    x[a] = (x[a] + x[b]) & 0xffffffff; x[d] = rotl(x[d] ^ x[a], 8)
    x[c] = (x[c] + x[d]) & 0xffffffff; x[b] = rotl(x[b] ^ x[c], 7)

def chacha_block(key, nonce, counter):
    constants = [0x61707865, 0x3320646e, 0x79622d32, 0x6b206574]
    key_u32 = list(struct.unpack('<8I', key))
    nonce_u32 = list(struct.unpack('<2I', nonce))

    # State layout (DJB ChaCha20 with 8-byte nonce):
    #   0- 3: Constants ("expand 32-byte k")
    #   4-11: Key (256 bits)
    #  12-13: Counter (64-bit, little-endian split)
    #  14-15: Nonce (64 bits)
    counter_u32 = [counter & 0xffffffff, (counter >> 32) & 0xffffffff]
    state = constants + key_u32 + counter_u32 + nonce_u32
    working_state = list(state)

    for _ in range(10):  # 20 rounds (10 double-rounds)
        quarter_round(working_state, 0, 4,  8, 12)
        quarter_round(working_state, 1, 5,  9, 13)
        quarter_round(working_state, 2, 6, 10, 14)
        quarter_round(working_state, 3, 7, 11, 15)
        quarter_round(working_state, 0, 5, 10, 15)
        quarter_round(working_state, 1, 6, 11, 12)
        quarter_round(working_state, 2, 7,  8, 13)
        quarter_round(working_state, 3, 4,  9, 14)

    out = b''
    for i in range(16):
        out += struct.pack('<I', (working_state[i] + state[i]) & 0xffffffff)
    return out

def chacha20_encrypt(key, nonce, plaintext):
    encrypted = b''
    num_blocks = (len(plaintext) + 63) // 64
    for i in range(num_blocks):
        block_keystream = chacha_block(key, nonce, i)
        chunk = plaintext[i * 64 : (i + 1) * 64]
        encrypted += bytes(a ^ b for a, b in zip(chunk, block_keystream[:len(chunk)]))
    return encrypted
