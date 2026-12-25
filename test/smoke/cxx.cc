// The C++ library, static constructors and exceptions.
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

struct Counter
{
  static int alive;
  Counter () { ++alive; }
  ~Counter () { --alive; }
};
int Counter::alive;
Counter global;

__attribute__ ((noinline)) void
fail (const std::string &why)
{
  Counter local;
  throw std::runtime_error (why);
}

int
main ()
{
  std::vector<std::string> words{"smoke", "ok"};

  if (Counter::alive != 1)
    return 2;
  try
    {
      fail (words[1]);
      return 3;
    }
  catch (const std::exception &error)
    {
      if (Counter::alive != 1)
	return 4;
      std::cout << words[0] << " " << error.what () << std::endl;
    }
  return 0;
}
