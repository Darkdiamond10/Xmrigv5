import sys
import re
import os
import json
import random

# Global state for encrypted strings
encrypted_strings = [] # List of (id, encrypted_bytes)
XOR_KEY = 0x5A

def encrypt_string_literal(s):
    """Encrypts a string literal and returns the C code to decrypt it."""
    # Handle C escape sequences if needed?
    # Python's raw string usually handles it, but let's be careful.
    # For this POC, we treat the string content as bytes.
    # s is the content inside quotes.

    # Simple conversion to bytes
    try:
        # Encode utf-8 to get bytes
        b = s.encode('utf-8')
    except:
        return f'"{s}"' # Fallback

    sid = len(encrypted_strings)
    # XOR Encrypt (including null terminator implicitly by appending 0)
    enc = [x ^ XOR_KEY for x in b]
    enc.append(0 ^ XOR_KEY) # Null terminator

    encrypted_strings.append((sid, enc))
    return f"csoa_decrypt({sid})"

def generate_header(out_path):
    """Generates the csoa_strings.h header file."""
    header = "#ifndef CSOA_STRINGS_H\n#define CSOA_STRINGS_H\n\n"
    header += "#include <stdlib.h>\n#include <string.h>\n\n"
    header += f"// CSOA Phase 3: Encrypted Strings (Key: {hex(XOR_KEY)})\n"

    if not encrypted_strings:
        header += "static char* csoa_decrypt(int id) { return \"\"; }\n"
        header += "#endif\n"
        with open(out_path, 'w') as f:
            f.write(header)
        return

    # Flatten data
    all_bytes = []
    offsets = []
    current_offset = 0

    for sid, bytes_val in encrypted_strings:
        offsets.append(str(current_offset))
        all_bytes.extend(str(b) for b in bytes_val)
        current_offset += len(bytes_val)

    header += f"static const unsigned char csoa_data[] = {{ {', '.join(all_bytes)} }};\n"
    header += f"static const size_t csoa_offsets[] = {{ {', '.join(offsets)} }};\n\n"

    # Decryption Function
    # Uses a rotating buffer to handle multiple calls in one statement (e.g. printf("%s %s", dec(0), dec(1)))
    header += """
static char* csoa_decrypt(int id) {
    if (id < 0 || id >= sizeof(csoa_offsets)/sizeof(size_t)) return "";

    size_t offset = csoa_offsets[id];
    // Thread-local storage to prevent race conditions in multi-threaded Miner
    static __thread char buffers[4][1024]; // Ring buffer (smaller per thread)
    static __thread int buf_idx = 0;
    char *buf = buffers[buf_idx++ % 4];

    const unsigned char *p = csoa_data + offset;
    int i = 0;
    while(1) {
        char c = (char)(*p ^ 0x5A);
        buf[i++] = c;
        if (c == 0) break;
        p++;
        if (i >= 1023) { buf[i] = 0; break; }
    }
    return buf;
}
"""
    header += "#endif\n"

    with open(out_path, 'w') as f:
        f.write(header)

def process_file(filepath, poly_map):
    try:
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
    except Exception as e:
        print(f"[!] Error reading {filepath}: {e}")
        return

    # SAFEGUARD: Disable string encryption in sensitive directories where
    # string literals are required for asm templates, static assertions, macros, or constexpr.
    # We still perform identifier renaming.
    enable_encryption = True

    # Blocklist for string encryption
    no_encrypt_dirs = [
        "src/crypto",       # ASM constraints
        "src/3rdparty",     # External deps
        "src/base/crypto",  # Macros, static_assert
        "src/core/config",  # constexpr
        "src/backend/opencl", # CL source code often stringified
        "src/backend/cuda",   # CUDA source code often stringified
        "src/base/io/Env.cpp", # Regex initialization with raw strings
        "src/base/io/log",    # String concatenation in Macros
        "src/base/io/Signals.cpp", # Logging macros
        "src/net/strategies",  # Often uses logging macros
        "src/base/kernel/config", # rapidjson templates and logging macros
        "src/base/kernel/Base.cpp", # Logging macros with concat
        "src/base/net",         # Logging macros and static_asserts
        "src/core/Controller.cpp", # Logging macros
        "src/core/Miner.cpp", # Logging macros
        "src/base/io/json", # rapidjson
        "src/base/kernel/Entry.cpp", # printf concatenation
        "src/base/kernel/Process.cpp", # fmt::format concatenation
        "src/base/tools",      # static_assert and low-level templates
        "src/base/api",        # rapidjson templates and macros
        "src/crypto/ghostrider/sph_types.h", # Inline asm string constraints
        "src/backend/common/benchmark", # Macros
        "src/backend/common/Workers.cpp", # Macros
        "src/backend/cpu",     # rapidjson templates and macros
        "src/backend/common/Hashrate.cpp", # Macros
        "src/App.cpp",         # Macros
        "src/Summary.cpp",     # Logging macros with colors
        "src/hw",              # Logging macros
        "src/net"              # Logging macros and rapidjson templates
    ]

    for d in no_encrypt_dirs:
        if d in filepath:
            enable_encryption = False
            break

    # Regex Tokenizer (Order Matters!)
    # 1. Preprocessor: Line starting with optional space then #
    #    We assume preprocessor directives are single lines mostly, but backslash continuation exists.
    #    The regex `^\s*#.*(\\\n.*)*` handles basic continuation.
    prep_pat = r'^\s*#.*(\\\n.*)*'

    # 2. Comments: //... or /*...*/
    comment_pat = r'//[^\n]*|/\*[\s\S]*?\*/'

    # 3. String Literals: "..."
    #    Handle escaped quotes inside string: \" and line continuations: \
    #    PLUS Raw String Literals: R"delim(...)delim"
    #    Regex for raw string: R"([^ ()\\\t\r\n\v\f]*) \( (.*?) \) \1 " (simplified, non-greedy match for content)
    #    We use a simpler approximation: R"marker( ... )marker"
    #    Matches R" followed by delimiter chars, (, anything, ), matching delimiter, "

    # Standard String
    std_str_pat = r'"(?:[^"\\]|\\.|\\\n)*"'

    # Raw String: R"delimiter(content)delimiter"
    # Note: Regex in Python for matching balanced delimiter is hard.
    # We will use a greedy match for R"(...)" which handles most cases in XMRig (usually no custom delimiter or simple one).
    # But XMRig config uses R"(...)" (no delimiter).
    # Pattern: R"delimiter\((.*?)\)delimiter"
    # Let's match generic R"..." first.

    raw_str_pat = r'R"([^ ()\\\t\r\n\v\f]*)\((?:.|\n)*?\)\1"'

    string_pat = f'{raw_str_pat}|{std_str_pat}'

    # 4. Identifiers: Words
    id_pat = r'\b[a-zA-Z_]\w*\b'

    # Compile with Multiline for ^ anchor
    master_pat = re.compile(
        f'(?P<preprocessor>{prep_pat})|(?P<comment>{comment_pat})|(?P<string>{string_pat})|(?P<identifier>{id_pat})',
        re.MULTILINE
    )

    def replacement(match):
        g = match.lastgroup
        text = match.group(0)

        if g == 'preprocessor':
            return text

        elif g == 'comment':
            return text

        elif g == 'string':
            # Check for Raw String Literal prefix
            if text.startswith('R"'):
                # Raw string - NEVER encrypt contents as they might contain config JSON or code
                # Also, we return it as is, so it effectively "consumes" the text, protecting keywords inside from identifier renaming.
                return text

            # Standard string
            # Extract inner content, stripping quotes
            inner = text[1:-1]
            if len(inner) < 2: return text

            # Encrypt only if enabled for this file
            if enable_encryption:
                return encrypt_string_literal(inner)
            return text

        elif g == 'identifier':
            if text in poly_map:
                return poly_map[text]
            return text

        return text

    # Apply transformation
    new_content = master_pat.sub(replacement, content)

    # Inject header if needed
    if "csoa_decrypt" in new_content:
        # Avoid double include
        if '#include "csoa_strings.h"' not in new_content:
            # Insert after last include or at top
            last_inc = new_content.rfind("#include")
            if last_inc != -1:
                end_of_inc = new_content.find("\n", last_inc)
                insert_pos = end_of_inc + 1
                new_content = new_content[:insert_pos] + '\n#include "csoa_strings.h"\n' + new_content[insert_pos:]
            else:
                new_content = '#include "csoa_strings.h"\n' + new_content

    try:
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(new_content)
    except Exception as e:
        print(f"[!] Error writing {filepath}: {e}")

def main():
    if len(sys.argv) < 3:
        print("Usage: python3 csoa_transform.py <poly_map.json> <source_dir>")
        sys.exit(1)

    map_file = sys.argv[1]
    source_dir = sys.argv[2]

    if not os.path.exists(map_file):
        print(f"[!] Map file not found: {map_file}")
        sys.exit(1)

    with open(map_file, 'r') as f:
        poly_map = json.load(f)

    print(f"[*] CSOA Engine Loaded. Rules: {len(poly_map)}")

    # Process files
    count = 0
    for root, dirs, files in os.walk(source_dir):
        # Skip 3rdparty to avoid breaking external deps
        if "3rdparty" in root: continue

        for file in files:
            if file.endswith((".cpp", ".h", ".c", ".hpp")):
                process_file(os.path.join(root, file), poly_map)
                count += 1

    print(f"[*] Processed {count} files.")

    # Write Header
    header_path = os.path.join(source_dir, "csoa_strings.h")
    generate_header(header_path)
    print(f"[*] Generated {header_path} with {len(encrypted_strings)} encrypted strings.")

if __name__ == "__main__":
    main()
