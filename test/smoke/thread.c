/* Threads and thread-local storage.  */
#include <pthread.h>
#include <stdio.h>

static __thread int local = 1;
static int total;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;

static void *
add (void *arg)
{
  for (int i = 0; i < 1000; i++)
    local++;
  pthread_mutex_lock (&lock);
  total += local;
  pthread_mutex_unlock (&lock);
  return arg;
}

int
main (void)
{
  pthread_t threads[4];
  void *result;

  for (int i = 0; i < 4; i++)
    if (pthread_create (&threads[i], NULL, add, &threads[i]) != 0)
      return 2;
  for (int i = 0; i < 4; i++)
    if (pthread_join (threads[i], &result) != 0 || result != &threads[i])
      return 3;
  if (total != 4004 || local != 1)
    return 4;
  puts ("smoke ok");
  return 0;
}
