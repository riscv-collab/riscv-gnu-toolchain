/* The C library, libm and the libgcc functions.  */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

volatile uint64_t big = 0x123456789abcdefULL;
volatile double two = 2.0;

int
main (int argc, char **argv)
{
  char text[32];
  char *copy = malloc (100);

  if (argc != 2 || strcmp (argv[1], "arg") != 0)
    return 2;
  if (copy == NULL || big / 1000 != 81985529216486ULL)
    return 3;
  if ((int) (sqrt (two) * 1000) != 1414 || (int) (pow (two, 10)) != 1024)
    return 4;
  snprintf (text, sizeof text, "%s %d", argv[1], 42);
  strcpy (copy, text);
  if (strcmp (copy, "arg 42") != 0)
    return 5;
  free (copy);
  puts ("smoke ok");
  return 0;
}
