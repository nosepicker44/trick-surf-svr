#pragma once
#include "svr_common.h"
#include "svr_fifo.h"

// Dynamic FIFO queue.

template <class T>
struct SvrDynQueue
{
    SvrDynFifo* fifo;

    inline bool init(s32 init_capacity)
    {
        fifo = svr_fifo_alloc(init_capacity, sizeof(T));
        return fifo != nullptr;
    }

    inline void free()
    {
        if (fifo)
        {
            svr_fifo_free(fifo);
            fifo = NULL;
        }
    }

    // Push a single item to the back.
    inline bool push(T* item) { return push_range(item, 1); }

    // Pop a single item from the front.
    inline bool pull(T* item)
    {
        return pull_range(item, 1);
    }

    // Push many items to the back.
    inline bool push_range(T* items, s32 num) { return fifo && num >= 0 && svr_fifo_write(fifo, items, num) == 0; }

    // Pull many items from the front.
    inline bool pull_range(T* dest, s32 num)
    {
        if (!fifo || num < 0 || num > svr_fifo_can_read(fifo))
        {
            return false;
        }

        return svr_fifo_read(fifo, dest, num) == 0;
    }

    inline s32 size()
    {
        return svr_fifo_can_read(fifo);
    }

    inline void clear()
    {
        svr_fifo_reset(fifo);
    }
};
