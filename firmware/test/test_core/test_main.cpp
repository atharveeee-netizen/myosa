#include "../../../tests/cpp/test_core.cpp"
#include <unity.h>

extern "C" {
void setUp(void) {}
void tearDown(void) {}
}

static void test_qcrt_core_suite(void) {
    TEST_ASSERT_EQUAL_INT(0, qcrt_run_all_core_tests());
}

int main(int, char**) {
    UNITY_BEGIN();
    RUN_TEST(test_qcrt_core_suite);
    return UNITY_END();
}
