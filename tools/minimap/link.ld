ENTRY(hook_fan)
SECTIONS { . = 0; .text : { KEEP(*(.text.first)) KEEP(*(.text .text.*)) } .rodata : { *(.rodata .rodata.*) } .data : { *(.data .data.*) }
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) *(.bss*) } }
