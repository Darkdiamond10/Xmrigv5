import argparse
import subprocess
import os
import random
import re
import sys
import tempfile

def run_command(cmd):
    try:
        subprocess.check_call(cmd, shell=True)
    except subprocess.CalledProcessError as e:
        print(f"[!] Error executing: {cmd}")
        sys.exit(1)

def get_text_sections(obj_file):
    try:
        # -h: Section headers
        output = subprocess.check_output(f"objdump -h {obj_file}", shell=True).decode()
        sections = []
        # Regex to find .text.* sections
        # Example line: "  1 .text.main    000000bb  ..."
        for line in output.splitlines():
            parts = line.split()
            if len(parts) > 1:
                sec_name = parts[1]
                if sec_name.startswith(".text."):
                    sections.append(sec_name)
        return sections
    except Exception as e:
        print(f"[!] Error parsing sections: {e}")
        return []

def main():
    parser = argparse.ArgumentParser(description="Metamorphic Builder for Stage 2")
    parser.add_argument("--src", required=True, help="Source file (C)")
    parser.add_argument("--out", required=True, help="Output ELF file")

    args = parser.parse_args()

    # Check if GCC is available
    if subprocess.call("which gcc", shell=True, stdout=subprocess.DEVNULL) != 0:
        print("[!] GCC not found.")
        sys.exit(1)

    base_name = os.path.splitext(os.path.basename(args.src))[0]
    # Use unique suffix to prevent race conditions during concurrent builds
    unique_id = f"{os.getpid()}_{os.urandom(4).hex()}"
    obj_file = f"{base_name}_{unique_id}.o"
    linker_script = f"{base_name}_{unique_id}_shuffle.ld"

    print(f"[*] Compiling {args.src} to object file with function sections...")
    # -fno-inline: Prevent inlining to keep functions separate
    # -ffunction-sections: Each function gets its own section
    # -fdata-sections: Each data item gets its own section
    run_command(f"gcc -c {args.src} -o {obj_file} -ffunction-sections -fdata-sections -fno-inline -fno-asynchronous-unwind-tables")

    print(f"[*] Extracting sections from {obj_file}...")
    sections = get_text_sections(obj_file)

    if not sections:
        print("[!] No shuffleable sections found. Is the source file empty or without functions?")
        # Still proceed, maybe just .text
        sections = []
    else:
        print(f"[*] Found {len(sections)} shuffleable text sections: {sections}")
        random.shuffle(sections)

    print(f"[*] Generating randomized linker script: {linker_script}...")

    # We use INSERT AFTER logic to inject our shuffled sections into the default linker script
    # This preserves standard library linking while shuffling our specific functions.
    # Note: We must be careful not to discard *(.text) or *(.text.*) completely, just prioritize our order.

    # The script:
    # SECTIONS {
    #   .text : {
    #     *(.text.func1)
    #     *(.text.func2)
    #     ...
    #     *(.text .text.*)  <-- Catch-all for anything else (libs, startup)
    #   }
    # } INSERT AFTER .init;

    insert_script = "SECTIONS {\n  .text : {\n"
    for sec in sections:
        insert_script += f"    *({sec})\n"
    insert_script += "    *(.text .text.*)\n"
    insert_script += "  }\n} INSERT AFTER .init;\n"

    with open(linker_script, "w") as f:
        f.write(insert_script)

    print(f"[*] Linking final binary {args.out}...")
    try:
        # Use -T to specify the script. Since it uses INSERT, it augments the default script.
        run_command(f"gcc {obj_file} -o {args.out} -Wl,-T,{linker_script}")
    except Exception as e:
        print(f"[!] Linking failed: {e}")
        sys.exit(1)

    print(f"[+] Build Complete: {args.out}")

    # Verify by printing symbol order (optional)
    # run_command(f"nm -n {args.out} | grep ' T ' | head -n 10")

    # Cleanup
    if os.path.exists(obj_file):
        os.remove(obj_file)
    if os.path.exists(linker_script):
        os.remove(linker_script)

if __name__ == "__main__":
    main()
