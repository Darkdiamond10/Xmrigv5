SECTIONS
{
    . = 0x0;
    .text : {
        *(.text.entry)
        *(.text)
        *(.text.*)
    }
    .rodata : {
        *(.rodata)
        *(.rodata.*)
    }
    .data : {
        *(.data)
        *(.data.*)
    }
    .bss : {
        *(.bss)
        *(.bss.*)
    }
    /DISCARD/ : {
        *(.eh_frame)
        *(.comment)
        *(.note.gnu.property)
    }
}
