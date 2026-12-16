#include "encoder_priv.h"
#include "encoder_state.h"

// Actual calls to audio and video codecs and container.

// Should be synchronized with proc_profile.cpp.
const RenderVideoInfo RENDER_VIDEO_INFOS[] =
{
    RenderVideoInfo { "dnxhr", "dnxhd", AV_PIX_FMT_YUV422P, &EncoderState::render_setup_dnxhr },
    RenderVideoInfo { "libx264", "libx264", AV_PIX_FMT_NV12, &EncoderState::render_setup_libx264 },
    RenderVideoInfo { "libx264_444", "libx264", AV_PIX_FMT_YUV444P, &EncoderState::render_setup_libx264 },
};

// Should be synchronized with proc_profile.cpp.
const RenderAudioInfo RENDER_AUDIO_INFOS[] =
{
    RenderAudioInfo { "aac", "aac_mf", AV_SAMPLE_FMT_S16, 0, NULL },
};

bool EncoderState::render_init()
{
    if (!render_frame_queue.init(RENDER_QUEUED_FRAMES) || !render_packet_queue.init(RENDER_QUEUED_PACKETS) ||
        !render_audio_queue.init(RENDER_QUEUED_AUDIO_BUFFERS) ||
        !render_recycled_video_frames.init(RENDER_QUEUED_FRAMES) ||
        !render_recycled_audio_frames.init(RENDER_QUEUED_FRAMES) ||
        !render_recycled_audio_buffers.init(RENDER_QUEUED_AUDIO_BUFFERS))
        return false;

    render_frame_wake_event_h = CreateEventA(NULL, FALSE, FALSE, NULL);
    render_packet_wake_event_h = CreateEventA(NULL, FALSE, FALSE, NULL);
    render_audio_wake_event_h = CreateEventA(NULL, FALSE, FALSE, NULL);

    // Allocate audio buffers on demand once the movie format is known.
    return render_frame_wake_event_h && render_packet_wake_event_h && render_audio_wake_event_h;
}

bool EncoderState::render_running()
{
    return svr_atom_load(&render_started) && !svr_atom_load(&render_queue_failed) &&
           svr_atom_load(&render_frame_thread_status) && svr_atom_load(&render_audio_thread_status) &&
           svr_atom_load(&render_packet_thread_status);
}

bool EncoderState::render_start()
{
    bool ret = false;
    s32 res;

    if (!render_init_output_context())
    {
        goto rfail;
    }

    if (!render_init_video())
    {
        goto rfail;
    }

    if (movie_params.use_audio)
    {
        if (!render_init_audio())
        {
            goto rfail;
        }
    }

    res = avformat_write_header(render_output_context, NULL);

    if (res < 0)
    {
        error("ERROR: Could not create render file header (%d)\n", res);
        goto rfail;
    }

    // Threads are ok at the start.
    svr_atom_store(&render_frame_thread_status, 1);
    svr_atom_store(&render_packet_thread_status, 1);
    svr_atom_store(&render_audio_thread_status, 1);

    render_frame_thread_message[0] = 0;
    render_packet_thread_message[0] = 0;
    render_audio_thread_message[0] = 0;

    // Be extra sure that these events are not triggered, so the threads enter a waiting state.
    ResetEvent(render_frame_wake_event_h);
    ResetEvent(render_packet_wake_event_h);
    ResetEvent(render_audio_wake_event_h);

    svr_atom_store(&render_queue_failed, 0);

    ret = true;
    goto rexit;

rfail:

rexit:
    return ret;
}

void EncoderState::render_free_static()
{
    svr_maybe_close_handle(&render_frame_wake_event_h);
    svr_maybe_close_handle(&render_packet_wake_event_h);
    svr_maybe_close_handle(&render_audio_wake_event_h);

    render_frame_queue.free();
    render_packet_queue.free();
    render_audio_queue.free();
    render_recycled_video_frames.free();
    render_recycled_audio_frames.free();
    render_recycled_audio_buffers.free();
}

void EncoderState::render_free_dynamic()
{
    // Drain producers before consumers. Failed workers cancel blocked writes,
    // including flush markers. Join every started thread before freeing FFmpeg.
    const bool finish = svr_atom_load(&render_started) != 0;
    while (render_running() && vid_drain_textures())
        render_submit_texture();

    if (render_audio_thread_h)
    {
        RenderAudioThreadInput end = {};
        if (render_running() && !render_audio_queue.push_wait(&end, [this] { return render_running(); }))
            svr_atom_store(&render_queue_failed, 1);
        SetEvent(render_audio_wake_event_h);
        WaitForSingleObject(render_audio_thread_h, INFINITE);
    }
    if (render_running() && movie_params.use_audio) render_flush_audio_fifo();
    if (render_frame_thread_h)
    {
        if (render_running() && render_video_ctx) render_encode_video_frame(NULL);
        if (render_running() && render_audio_ctx) render_encode_audio_frame(NULL);
        SetEvent(render_frame_wake_event_h);
        WaitForSingleObject(render_frame_thread_h, INFINITE);
    }
    if (render_packet_thread_h)
    {
        AVPacket* end = NULL;
        if (render_running() && !render_packet_queue.push_wait(&end, [this] { return render_running(); }))
            svr_atom_store(&render_queue_failed, 1);
        SetEvent(render_packet_wake_event_h);
        WaitForSingleObject(render_packet_thread_h, INFINITE);
    }
    if (finish && !render_check_thread_errors() && av_write_trailer(render_output_context) < 0)
        error("Could not finalize movie trailer");

    if (render_output_context)
    {
        if (render_output_context->pb && avio_closep(&render_output_context->pb) < 0)
            error("Could not flush movie output");

        avformat_free_context(render_output_context);
        render_output_context = NULL;
    }

    avcodec_free_context(&render_video_ctx);
    avcodec_free_context(&render_audio_ctx);

    render_video_stream = NULL;
    render_audio_stream = NULL;

    render_video_info = NULL;
    render_audio_info = NULL;

    render_container = NULL;

    svr_atom_store(&render_started, 0);

    render_video_pts = 0;
    render_audio_pts = 0;

    render_free_recycled_stuff();
    render_free_lingering_thread_inputs();

    svr_maybe_close_handle(&render_frame_thread_h);
    svr_maybe_close_handle(&render_packet_thread_h);
    svr_maybe_close_handle(&render_audio_thread_h);
}

// Find the structure matching the configuration in the movie profile.
bool EncoderState::render_setup_video_info()
{
    for (s32 i = 0; i < SVR_ARRAY_SIZE(RENDER_VIDEO_INFOS); i++)
    {
        const RenderVideoInfo* info = &RENDER_VIDEO_INFOS[i];

        if (!strcmp(info->profile_name, movie_params.video_encoder))
        {
            render_video_info = info;
            return true;
        }
    }

    error("ERROR: No video encoder was found with name %s\n", movie_params.video_encoder);
    return false;
}

// Find the structure matching the configuration in the movie profile.
bool EncoderState::render_setup_audio_info()
{
    for (s32 i = 0; i < SVR_ARRAY_SIZE(RENDER_AUDIO_INFOS); i++)
    {
        const RenderAudioInfo* info = &RENDER_AUDIO_INFOS[i];

        if (!strcmp(info->profile_name, movie_params.audio_encoder))
        {
            render_audio_info = info;
            return true;
        }
    }

    error("ERROR: No audio encoder was found with name %s\n", movie_params.audio_encoder);
    return false;
}

bool EncoderState::render_init_output_context()
{
    bool ret = false;

    // Guess container based on extension.
    render_container = av_guess_format(NULL, movie_params.dest_file, NULL);

    if (render_container == NULL)
    {
        error("ERROR: Could not find any possible container for rendering%s\n", movie_params.dest_file);
        return false;
    }

    if (render_container->flags & AVFMT_NOFILE)
    {
        error("ERROR: Container %s is not for render file output\n", render_container->name);
        return false;
    }

    s32 res = avformat_alloc_output_context2(&render_output_context, render_container, NULL, NULL);

    if (res < 0)
    {
        error("ERROR: Could not create render output context (%d)\n", res);
        goto rfail;
    }

    res = avio_open2(&render_output_context->pb, movie_params.dest_file, AVIO_FLAG_WRITE, NULL, NULL);

    if (res < 0)
    {
        error("ERROR: Could not create render output file (%d)\n", res);
        goto rfail;
    }

    ret = true;
    goto rexit;

rfail:

rexit:
    return ret;
}

bool EncoderState::render_init_video()
{
    bool ret = false;
    s32 res;

    if (!render_setup_video_info())
    {
        return false;
    }

    // Time base for video. Always based in seconds, so 1/60 for example.
    AVRational video_q = av_make_q(1, movie_params.video_fps);

    const AVCodec* codec = avcodec_find_encoder_by_name(render_video_info->codec_name);

    // Maybe seems silly but this is possible to happen if someone replaces the dlls or something.
    if (codec == NULL)
    {
        error("ERROR: No video encoder with name %s was found\n", render_video_info->codec_name);
        goto rfail;
    }

    res = avformat_query_codec(render_container, codec->id, FF_COMPLIANCE_EXPERIMENTAL);

    if (res <= 0)
    {
        error("ERROR: Encoder %s cannot be used in container %s (%d)\n", codec->name, render_container->name, res);
        goto rfail;
    }

    render_video_stream = avformat_new_stream(render_output_context, codec);

    if (render_video_stream == NULL)
    {
        error("ERROR: Could not create render video stream\n");
        goto rfail;
    }

    render_video_stream->id = render_output_context->nb_streams - 1;

    render_video_ctx = avcodec_alloc_context3(codec);

    if (render_video_ctx == NULL)
    {
        error("ERROR: Could not create video render codec context\n");
        goto rfail;
    }

    render_video_ctx->bit_rate = 0;
    render_video_ctx->width = movie_params.video_width;
    render_video_ctx->height = movie_params.video_height;
    render_video_ctx->time_base = video_q;
    render_video_ctx->pix_fmt = render_video_info->pixel_format;
    render_video_ctx->color_primaries = AVCOL_PRI_BT709;
    render_video_ctx->color_trc = AVCOL_TRC_BT709;
    render_video_ctx->color_range = AVCOL_RANGE_MPEG;
    render_video_ctx->colorspace = AVCOL_SPC_BT709;

    render_video_stream->time_base = render_video_ctx->time_base;
    render_video_stream->avg_frame_rate = av_inv_q(render_video_ctx->time_base);

    if (render_output_context->oformat->flags & AVFMT_GLOBALHEADER)
    {
        render_video_ctx->flags |= AV_CODEC_FLAG_GLOBAL_HEADER;
    }

    render_video_ctx->thread_count = 0; // Use all threads.

    if (render_video_info->setup)
    {
        (this->*render_video_info->setup)();
    }

    res = avcodec_open2(render_video_ctx, codec, NULL);

    if (res < 0)
    {
        error("ERROR: Could not open render video codec (%d)\n", res);
        goto rfail;
    }

    res = avcodec_parameters_from_context(render_video_stream->codecpar, render_video_ctx);

    if (res < 0)
    {
        error("ERROR: Could not transfer render video codec parameters to stream (%d)\n", res);
        goto rfail;
    }

    ret = true;
    goto rexit;

rfail:

rexit:
    return ret;
}

bool EncoderState::render_init_audio()
{
    if (!render_setup_audio_info()) return false;
    if (movie_params.audio_channels < 1 || movie_params.audio_channels > AUDIO_MAX_CHANS)
    {
        error("ERROR: Unsupported audio channel count %d\n", movie_params.audio_channels);
        return false;
    }

    // Do not add an output stream until the codec has opened. Media Foundation
    // can be present without an AAC transform, notably on Proton.
    auto open_codec = [this]() -> int
    {
        const auto* info = render_audio_info;
        const AVCodec* codec = avcodec_find_encoder_by_name(info->codec_name);
        if (!codec) return AVERROR_ENCODER_NOT_FOUND;
        if (avformat_query_codec(render_container, codec->id, FF_COMPLIANCE_EXPERIMENTAL) <= 0)
            return AVERROR(EINVAL);

        render_audio_ctx = avcodec_alloc_context3(codec);
        if (!render_audio_ctx) return AVERROR(ENOMEM);

        av_channel_layout_default(&render_audio_ctx->ch_layout, movie_params.audio_channels);
        render_audio_ctx->sample_fmt = info->sample_format;
        render_audio_ctx->sample_rate = info->hz ? info->hz : movie_params.audio_hz;
        render_audio_ctx->time_base = av_make_q(1, render_audio_ctx->sample_rate);
        render_audio_ctx->thread_count = 0;
        render_audio_ctx->bit_rate = 256 * 1000;
        if (render_output_context->oformat->flags & AVFMT_GLOBALHEADER)
            render_audio_ctx->flags |= AV_CODEC_FLAG_GLOBAL_HEADER;
        if (info->setup) (this->*info->setup)();
        return avcodec_open2(render_audio_ctx, codec, NULL);
    };

    int res = open_codec();
    if (res < 0 && res != AVERROR(ENOMEM) && !strcmp(render_audio_info->codec_name, "aac_mf"))
    {
        static const RenderAudioInfo software_aac = {"aac", "aac", AV_SAMPLE_FMT_FLTP, 0, NULL};
        svr_log("Media Foundation AAC unavailable (%d), trying FFmpeg software AAC\n", res);
        avcodec_free_context(&render_audio_ctx);
        render_audio_info = &software_aac;
        res = open_codec();
    }
    if (res < 0)
    {
        error("ERROR: Could not open audio encoder %s for %s (%d)\n",
              render_audio_info->codec_name, render_container->name, res);
        return false;
    }

    const AVCodec* codec = render_audio_ctx->codec;
    if (codec->capabilities & AV_CODEC_CAP_VARIABLE_FRAME_SIZE)
        render_audio_ctx->frame_size = 512;
    if (render_audio_ctx->frame_size <= 0)
    {
        error("ERROR: Audio encoder did not supply a valid frame size\n");
        return false;
    }
    render_audio_stream = avformat_new_stream(render_output_context, codec);
    if (!render_audio_stream)
    {
        error("ERROR: Could not create render audio stream\n");
        return false;
    }
    render_audio_stream->id = render_output_context->nb_streams - 1;
    render_audio_stream->time_base = render_audio_ctx->time_base;
    res = avcodec_parameters_from_context(render_audio_stream->codecpar, render_audio_ctx);
    if (res < 0)
    {
        error("ERROR: Could not transfer render audio codec parameters to stream (%d)\n", res);
        return false;
    }
    return true;
}

bool EncoderState::render_check_thread_errors()
{
    // Frame thread broke. Nothing more can be submitted.
    if (svr_atom_load(&render_frame_thread_status) == 0)
    {
        error("%s", render_frame_thread_message);
        return true;
    }

    // Packet thread broke. Nothing more can be submitted.
    if (svr_atom_load(&render_packet_thread_status) == 0)
    {
        error("%s", render_packet_thread_message);
        return true;
    }

    // Audio thread broke. Nothing more can be submitted.
    if (svr_atom_load(&render_audio_thread_status) == 0)
    {
        error("%s", render_audio_thread_message);
        return true;
    }

    if (svr_atom_load(&render_queue_failed))
    {
        error("Could not queue encoder data or allocate a writable buffer");
        return true;
    }

    return false;
}

// The shared game texture has been updated at this point.
bool EncoderState::render_receive_video()
{
    bool ret = false;

    if (render_check_thread_errors())
    {
        goto rfail;
    }

    // Submit enough textures so there is enough distance between the write head and the read head.
    // This way we can mitigate the pipeline stalls a bit.

    vid_push_texture_for_conversion();

    if (vid_can_map_now())
    {
        render_submit_texture();
    }

    ret = !render_check_thread_errors();
    goto rexit;

rfail:

rexit:
    return ret;
}

// The shared audio samples have been updated at this point.
bool EncoderState::render_receive_audio()
{
    bool ret = false;

    if (render_check_thread_errors())
    {
        goto rfail;
    }

    // Copy to a new buffer and pass to the audio thread. The audio thread will convert if needed and pass to the encoder.
    // If we don't need to do anything, just pass it along without going through the thread.

    if (audio_need_conversion())
    {
        RenderAudioThreadInput input = render_get_new_audio_buffer(shared_mem_ptr->waiting_audio_samples);

        s32 size = render_get_audio_buffer_size(shared_mem_ptr->waiting_audio_samples);
        if (!input.mem)
        {
            error("Could not allocate audio buffer");
            return false;
        }
        memcpy(input.mem, shared_audio_buffer, size);

        if (!render_audio_queue.push_wait(&input, [this] { return render_running(); }))
        {
            svr_free(input.mem);
            svr_atom_store(&render_queue_failed, 1);
            render_check_thread_errors();
            return false;
        }

        SetEvent(render_audio_wake_event_h); // Notify audio thread.
    }

    else
    {
        RenderAudioThreadInput input = {};
        input.mem = shared_audio_buffer;
        input.num_samples = shared_mem_ptr->waiting_audio_samples;

        render_give_audio_thread_input(&input);
    }

    ret = !render_check_thread_errors();
    goto rexit;

rfail:

rexit:
    return ret;
}

void EncoderState::render_give_audio_thread_input(RenderAudioThreadInput* input)
{
    audio_convert_to_codec_samples(input);

    // Must submit everything in the fifo so things don't start drifting away.
    // It's possible that this doesn't do anything in case there aren't enough samples to cover the needed frame size.
    render_submit_audio_fifo();
}

// Some encoders need a fixed amount of samples every iteration (except the last).
// We may be getting less samples from the game, so we have to queue the samples up until we have enough to submit.
// Call this when rendering is stopping to submit the slack.
void EncoderState::render_flush_audio_fifo()
{
    s32 num_remaining = audio_num_queued_samples();

    while (render_running() && num_remaining > 0)
    {
        s32 num_samples = svr_min(num_remaining, render_audio_ctx->frame_size); // Ok for the last submit to have less samples than the frame size.
        render_encode_frame_from_audio_fifo(num_samples);
        num_remaining -= num_samples;
    }
}

// Some encoders need a fixed amount of samples every iteration (except the last).
// We may be getting less samples from the game, so we have to queue the samples up until we have enough to submit.
// Call this during rendering to submit all possible audio frames.
void EncoderState::render_submit_audio_fifo()
{
    s32 num_remaining = audio_num_queued_samples();

    while (render_running() && num_remaining >= render_audio_ctx->frame_size)
    {
        render_encode_frame_from_audio_fifo(render_audio_ctx->frame_size); // Every submission must have the same size in this case.
        num_remaining -= render_audio_ctx->frame_size;
    }
}

// Common code for render_submit_audio_fifo and render_flush_audio_fifo.
void EncoderState::render_encode_frame_from_audio_fifo(s32 num_samples)
{
    AVFrame* frame = render_get_new_audio_frame();
    if (!frame)
    {
        svr_atom_store(&render_queue_failed, 1);
        return;
    }
    frame->pts = render_audio_pts;

    // Override the number of samples.
    // The frame has a capacity of the expected codec frame size allocated.
    // For the last frames, we will not be using the full capacity.
    frame->nb_samples = num_samples;

    audio_copy_samples_to_frame(frame, num_samples);

    render_audio_pts += num_samples;

    render_encode_audio_frame(frame);
}

void EncoderState::render_encode_video_frame(AVFrame* frame)
{
    render_encode_frame(render_video_ctx, render_video_stream, frame, AVMEDIA_TYPE_VIDEO);
}

void EncoderState::render_encode_audio_frame(AVFrame* frame)
{
    render_encode_frame(render_audio_ctx, render_audio_stream, frame, AVMEDIA_TYPE_AUDIO);
}

void EncoderState::render_encode_frame(AVCodecContext* ctx, AVStream* stream, AVFrame* frame, AVMediaType type)
{
    // Send to frame thread.

    RenderFrameThreadInput input = {};
    input.ctx = ctx;
    input.frame = frame;
    input.stream = stream;
    input.type = type;

    if (!render_frame_queue.push_wait(&input, [this] { return render_running(); }))
    {
        av_frame_free(&frame);
        svr_atom_store(&render_queue_failed, 1);
        return;
    }

    SetEvent(render_frame_wake_event_h); // Notify frame thread.
}

AVFrame* EncoderState::render_get_new_video_frame()
{
    AVFrame* ret = NULL;
    s32 res;

    // Fast and good if we can reuse.
    if (render_recycled_video_frames.pull(&ret))
    {
        if (av_frame_make_writable(ret) < 0) goto rfail;
        return ret;
    }

    ret = av_frame_alloc();

    if (ret == NULL)
    {
        goto rfail;
    }

    ret->format = render_video_ctx->pix_fmt;
    ret->width = render_video_ctx->width;
    ret->height = render_video_ctx->height;

    // Allocate buffers for frame.
    res = av_frame_get_buffer(ret, 0);

    if (res < 0)
    {
        goto rfail;
    }

    goto rexit;

rfail:
    av_frame_free(&ret);

rexit:
    return ret;
}

AVFrame* EncoderState::render_get_new_audio_frame()
{
    AVFrame* ret = NULL;
    s32 res;

    // Fast and good if we can reuse.
    if (render_recycled_audio_frames.pull(&ret))
    {
        if (av_frame_make_writable(ret) < 0) goto rfail;
        return ret;
    }

    ret = av_frame_alloc();

    if (ret == NULL)
    {
        goto rfail;
    }

    ret->format = render_audio_ctx->sample_fmt;
    ret->ch_layout = render_audio_ctx->ch_layout;
    ret->sample_rate = render_audio_ctx->sample_rate;
    ret->nb_samples = render_audio_ctx->frame_size; // All submitted audio frames will have this amount of samples, except the last.

    // Allocate buffers for frame.
    res = av_frame_get_buffer(ret, 0);

    if (res < 0)
    {
        goto rfail;
    }

    goto rexit;

rfail:
    av_frame_free(&ret);

rexit:
    return ret;
}

RenderAudioThreadInput EncoderState::render_alloc_audio_buffer()
{
    s32 capacity = render_get_audio_buffer_size(ENCODER_MAX_SAMPLES);

    RenderAudioThreadInput ret = {};
    ret.mem = svr_alloc(capacity);
    ret.num_samples = ENCODER_MAX_SAMPLES;

    return ret;
}

RenderAudioThreadInput EncoderState::render_get_new_audio_buffer(s32 num_samples)
{
    RenderAudioThreadInput ret = {};

    // Fast and good if we can reuse.
    if (render_recycled_audio_buffers.pull(&ret))
    {
        ret.num_samples = num_samples;
        return ret;
    }

    ret = render_alloc_audio_buffer();
    ret.num_samples = num_samples;
    return ret;
}

s32 EncoderState::render_get_audio_buffer_size(s32 num_samples)
{
    s32 bytes_per_sample = movie_params.audio_bits >> 3;
    s32 size = bytes_per_sample * movie_params.audio_channels * num_samples;
    return size;
}

// Free the allocated buffers in the recycled stuff.
void EncoderState::render_free_recycled_stuff()
{
    AVFrame* frame = NULL;

    while (render_recycled_video_frames.pull(&frame))
    {
        av_frame_free(&frame);
    }

    while (render_recycled_audio_frames.pull(&frame))
    {
        av_frame_free(&frame);
    }

    RenderAudioThreadInput audio_input = {};

    while (render_recycled_audio_buffers.pull(&audio_input))
    {
        svr_free(audio_input.mem);
    }
}

// Free any lingering objects that got stuck in a thread input queue that could
// not be processed because some error.
void EncoderState::render_free_lingering_thread_inputs()
{
    RenderAudioThreadInput audio_input = {};

    while (render_audio_queue.pull(&audio_input))
    {
        svr_free(audio_input.mem);
    }

    AVPacket* packet_input = NULL;

    while (render_packet_queue.pull(&packet_input))
    {
        av_packet_free(&packet_input);
    }

    RenderFrameThreadInput frame_input = {};

    while (render_frame_queue.pull(&frame_input))
    {
        av_frame_free(&frame_input.frame);
    }
}

void EncoderState::render_submit_texture()
{
    AVFrame* frame = render_get_new_video_frame();
    if (!frame)
    {
        svr_atom_store(&render_queue_failed, 1);
        return;
    }
    frame->pts = render_video_pts;

    vid_download_texture_into_frame(frame);
    render_encode_video_frame(frame);

    render_video_pts++;
}
