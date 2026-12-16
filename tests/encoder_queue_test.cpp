// Windows x64. Stress the same locked queues used by the FFmpeg workers.
#include "../src/svr_common/svr_locked_queue.h"
#include <atomic>
#include <cassert>
#include <cstdio>

struct Descriptor
{
    s64 id;
    s64 reserved[3];
};

static SvrLockedQueue<Descriptor> queue{};
static std::atomic_bool running{true};
static std::atomic_bool failed{false};

static DWORD WINAPI produce(void*)
{
    for (s64 i = 1; i <= 33001; ++i)
    {
        Descriptor d{i == 33001 ? 0 : i};
        if (!queue.push_wait(&d, [] { return running.load(); }))
        {
            failed.store(true);
            return 1;
        }
    }
    return 0;
}

int main()
{
    // A dynamic FIFO may reject a write. Its caller must see the failure.
    SvrDynQueue<Descriptor> dynamic{};
    assert(dynamic.init(32));
    Descriptor d{};
    int accepted = 0;
    for (int i = 0; i < 33000; ++i)
        if (dynamic.push(&d)) ++accepted;
    assert(accepted == 32768 && dynamic.size() == accepted);
    dynamic.free();

    assert(queue.init(32));
    HANDLE writer = CreateThread(nullptr, 0, produce, nullptr, 0, nullptr);
    assert(writer);
    Sleep(20);
    assert(WaitForSingleObject(writer, 0) == WAIT_TIMEOUT);
    for (int i = 1; i <= 33001; ++i)
    {
        DWORD start = GetTickCount();
        while (!queue.pull(&d))
        {
            assert(!failed.load() && GetTickCount() - start < 5000);
            SwitchToThread();
        }
        assert(d.id == (i == 33001 ? 0 : i));
        if (i % 173 == 0) Sleep(1);
    }
    assert(WaitForSingleObject(writer, 5000) == WAIT_OBJECT_0);
    CloseHandle(writer);
    assert(!failed.load() && !queue.pull(&d));

    // Simulate downstream failure while the producer is blocked.
    writer = CreateThread(nullptr, 0, produce, nullptr, 0, nullptr);
    assert(writer);
    Sleep(20);
    running.store(false);
    assert(WaitForSingleObject(writer, 1000) == WAIT_OBJECT_0);
    CloseHandle(writer);
    assert(failed.load() && queue.items.size() <= 32);
    queue.free();
    puts("33,000 descriptors and flush marker received in order. Blocked producer cancelled.");
}
