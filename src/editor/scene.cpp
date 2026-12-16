// Small software depth buffer for scrubbing the actual BSP on machines without
// an OpenGL driver. SVR still uses the game's own materials and lighting.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

namespace
{
struct Point { float x, y, z; };
struct Triangle { uint32_t a, b, c, rgb; };
struct Target
{
    int w, h;
    uint32_t *pixels;
    std::vector<float> depth;

    void fill(Point a, Point b, Point c, uint32_t color)
    {
        if (a.y > b.y) std::swap(a,b);
        if (a.y > c.y) std::swap(a,c);
        if (b.y > c.y) std::swap(b,c);
        if (a.y >= h || c.y <= 0 || c.y - a.y < 0.001f) return;
        int start = int(std::ceil(std::max(0.f,a.y)));
        int end = int(std::ceil(std::min(float(h),c.y)));
        for (int y = start; y < end; ++y)
        {
            Point p = y < b.y ? a : b, q = y < b.y ? b : c;
            float t = (y - a.y) / (c.y - a.y), u = (y - p.y) / (q.y - p.y);
            float x1 = a.x + t * (c.x - a.x), x2 = p.x + u * (q.x - p.x);
            float z1 = a.z + t * (c.z - a.z), z2 = p.z + u * (q.z - p.z);
            if (x1 > x2) { std::swap(x1,x2); std::swap(z1,z2); }
            if (x1 >= w || x2 <= 0 || x2 - x1 < .001f) continue;
            int left = int(std::ceil(std::max(x1,0.f))), right = int(std::ceil(std::min(x2,float(w))));
            float dz = (z2 - z1) / (x2 - x1);
            float z = z1 + (left - x1) * dz;
            for (int i = y*w + left; i < y*w + right; ++i, z += dz)
            {
                if (depth[i] >= z) continue;
                depth[i] = z;
                // Aerial perspective separates distant ramps from the foreground.
                uint32_t f = uint32_t(181.f / (1.f + z * 2200.f));
                constexpr uint32_t mask = 0xff00ff, fog = 0x87bed5;
                auto blend = [&](uint32_t a, uint32_t b) {
                    return (((a & mask)*(256-f) + (b & mask)*f) >> 8) & mask;
                };
                pixels[i] = 0xff000000 | blend(color,fog) | (blend(color>>8,fog>>8)<<8);
            }
        }
    }
};
}

#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif
API int preview_draw(uint32_t *pixels, int w, int h, const Point *vertices, unsigned count,
                     const Triangle *triangles, unsigned faces, const float *eye, float pitch, float yaw, float fov)
{
    if (w < 1 || h < 1 || w > 4096 || h > 4096 || !(fov >= 30 && fov <= 140)) return 0;
    try
    {
        Target target{w,h,pixels,std::vector<float>(w*h)};
        for (int y = 0; y < h; ++y)
        {
            int v = std::min(95, 170*y/h);
            uint32_t sky = 0xff467496 + (v << 16) + ((v*4/5)<<8) + v*2/3;
            std::fill_n(pixels+y*w,w,sky);
        }
        constexpr float rad = 0.01745329252f, nearZ = 2;
        float cy = std::cos(yaw*rad), sy = std::sin(yaw*rad);
        float cp = std::cos(pitch*rad), sp = std::sin(pitch*rad);
        float focal = h * (2.f/3) / std::tan(fov*rad*.5f); // Source FOV is horizontal at 4:3.
        std::vector<Point> local(count);
        std::vector<unsigned char> outside(count);
        for (unsigned i = 0; i < count; ++i)
        {
            float x = vertices[i].x-eye[0], y = vertices[i].y-eye[1], z = vertices[i].z-eye[2];
            float forward = x*cy + y*sy;
            Point v{focal*(x*sy-y*cy), -focal*(forward*sp+z*cp), forward*cp-z*sp};
            if (!std::isfinite(v.x) || !std::isfinite(v.y) || !std::isfinite(v.z) || std::abs(v.z)>1e8f)
                return 0;
            local[i] = v;
            outside[i] = (v.z < nearZ) | ((v.x < -w*.5f*v.z)<<1) | ((v.x > w*.5f*v.z)<<2)
                           | ((v.y < -h*.5f*v.z)<<3) | ((v.y > h*.5f*v.z)<<4);
        }
        for (unsigned i = 0; i < faces; ++i)
        {
            const auto &tri = triangles[i];
            if (std::max({tri.a,tri.b,tri.c}) >= count) return 0;
            if (outside[tri.a] & outside[tri.b] & outside[tri.c]) continue;
            Point polygon[4], prev = local[tri.c];
            int n = 0;
            for (Point p : {local[tri.a],local[tri.b],local[tri.c]})
            {
                if ((p.z < nearZ) != (prev.z < nearZ))
                {
                    float t = (nearZ-prev.z)/(p.z-prev.z);
                    polygon[n++] = {prev.x+t*(p.x-prev.x),prev.y+t*(p.y-prev.y),nearZ};
                }
                if (p.z >= nearZ) polygon[n++] = p;
                prev = p;
            }
            for (int k = 0; k < n; ++k)
            {
                Point &p = polygon[k];
                p.z = 1.f / p.z;
                p.x = w*.5f + p.x*p.z;
                p.y = h*.5f + p.y*p.z;
            }
            for (int k = 2; k < n; ++k) target.fill(polygon[0],polygon[k-1],polygon[k],tri.rgb);
        }
        return 1;
    }
    catch (...) { return 0; }
}
