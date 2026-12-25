/* On a PC: what uniLoader says goes nowhere */
#define KERN_ERR	3
#define KERN_INFO	6
#define printk(level, ...)	do { } while (0)
