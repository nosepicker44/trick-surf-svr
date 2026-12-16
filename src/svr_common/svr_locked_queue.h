#pragma once
#include "svr_common.h"
#include "svr_queue.h"
#include <Windows.h>

// Fixed-capacity producer/consumer queue. The owner supplies a cancellation
// predicate so a failed downstream worker cannot strand a producer on shutdown.
template <class T>
struct SvrLockedQueue
{
    SvrDynQueue<T> items;
    SRWLOCK lock;
    CONDITION_VARIABLE space;
    s32 limit;

    inline bool init(s32 capacity)
    {
        InitializeSRWLock(&lock);
        InitializeConditionVariable(&space);
        limit = capacity;
        return items.init(capacity);
    }

    inline void free() { items.free(); }

    // Recycling is optional. A full cache returns ownership to the caller.
    bool try_push(T* item)
    {
        AcquireSRWLockExclusive(&lock);
        const bool ok = items.size() < limit && items.push(item);
        ReleaseSRWLockExclusive(&lock);
        return ok;
    }

    template <class Running> bool push_wait(T* item, Running running)
    {
        AcquireSRWLockExclusive(&lock);
        while (items.size() == limit && running())
        {
            if (!SleepConditionVariableSRW(&space, &lock, 50, 0) && GetLastError() != ERROR_TIMEOUT)
            {
                ReleaseSRWLockExclusive(&lock);
                return false;
            }
        }
        const bool ok = running() && items.push(item);
        ReleaseSRWLockExclusive(&lock);
        return ok;
    }

    inline bool pull(T* item)
    {
        AcquireSRWLockExclusive(&lock);
        const bool ok = items.pull(item);
        ReleaseSRWLockExclusive(&lock);
        if (ok) WakeConditionVariable(&space);
        return ok;
    }
};
