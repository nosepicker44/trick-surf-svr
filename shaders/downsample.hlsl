// Downsample from 128 bpp to 32 bpp.

Texture2D<float4> source_texture : register(t0);
RWTexture2D<unorm float4> dest_texture : register(u0);

float4 from_linear(float4 v)
{
    return pow(max(v, 0.0f), 1.0f / 2.2f);
}

// This must be synchronized with the compute shader Dispatch call in CPU code!
[numthreads(8, 8, 1)]
void main(uint3 dtid : SV_DispatchThreadID)
{
    uint2 pos = dtid.xy;
    uint2 src, dst;
    source_texture.GetDimensions(src.x, src.y);
    dest_texture.GetDimensions(dst.x, dst.y);
    if (any(pos >= dst)) return;
    if (all(src == dst))
    {
        dest_texture[pos] = from_linear(source_texture.Load(dtid));
        return;
    }

    // 2560x1440 to 1920x1080. A 4/3-wide footprint spans two source
    // pixels per axis. Integrate in linear light before drawing the HUD.
    uint2 p = (pos * 4u) / 3u;
    float2 f = float2((pos % 3u) + 1u) * 0.25f;
    float4 top = lerp(source_texture[p], source_texture[p + uint2(1, 0)], f.x);
    float4 bottom = lerp(source_texture[p + uint2(0, 1)], source_texture[p + uint2(1, 1)], f.x);
    dest_texture[pos] = from_linear(lerp(top, bottom, f.y));
}
