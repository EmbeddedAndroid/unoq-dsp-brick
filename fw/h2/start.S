/* SPDX-License-Identifier: Apache-2.0 */
/*
 * Start of the boot loader, in place of stake/bootvm_entry.S of H2 and of the
 * start files and exit() of a C library. loadlinux needs no more.
 */
#define STACK_SIZE 4096

	.section .entry, "ax", @progbits
	.p2align 12
	.globl __bootvm_entry_point
	.type __bootvm_entry_point, @function
__bootvm_entry_point:
	r0 = ##_SDA_BASE_
	gp = r0
	r0 = ##__bss_start
	r1 = ##_end
	r3:2 = #0
1:	memd(r0++#8) = r3:2
	p0 = cmp.gtu(r1, r0)
	if (p0) jump 1b

	r29 = ##stack + STACK_SIZE
	r30 = #0
	r1:0 = #0
	call main
	/* main() returns when Zephyr has stopped for good. */
	.size __bootvm_entry_point, . - __bootvm_entry_point

	.globl exit
	.type exit, @function
exit:
	call h2_vmtrap_wait
	jump exit
	.size exit, . - exit

	.section .bss.stack, "aw", @nobits
	.p2align 3
stack:
	.space STACK_SIZE
