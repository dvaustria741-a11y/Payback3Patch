ENTRY(radio_ui_hook)
SECTIONS {
  . = 0;
  .text : { KEEP(*(.text.radio_ui_hook)) *(.text .text.*) }
  .rodata : { *(.rodata .rodata.*) }
  .data : { *(.data .data.*) }
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) *(.bss*) }
}
