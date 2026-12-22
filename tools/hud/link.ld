ENTRY(hook_a)
SECTIONS { . = 0; .text : { KEEP(*(.text.first)) *(.text .text.*) } .rodata : { *(.rodata .rodata.*) } .data : { *(.data .data.*) }
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) *(.bss*) } }
