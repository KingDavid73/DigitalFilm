// OpenCL 1.2. Keep the record planes on the device from density to scan.
// Match NumPy rounding between operations, including at grain bin edges.
#pragma OPENCL EXTENSION cl_khr_fp64 : enable
#pragma OPENCL FP_CONTRACT OFF
inline float quotient(float a, float b) {
    return (float)((double)a / (double)b);
}

inline float interpolate(__global const float *curve, float position, int last) {
    float t = clamp(position, 0.f, (float)last);
    int k = min((int)t, last - 1);
    return curve[k] + (t - (float)k) * (curve[k+1] - curve[k]);
}

__kernel void density(__global const float *log_h, __global const float *curves,
                      __global float *layers, int pixels, int last, float origin, float scale) {
    int i = get_global_id(0), c = i / pixels;
    float t = (log_h[(i % pixels) * (get_global_size(0) / pixels) + c] - origin) * scale;
    layers[i] = interpolate(curves + c * (last+1), t, last);
}

// Half-sample symmetric extension, including narrow strips.
inline int reflect_index(int j, int n) {
    if ((uint)j < (uint)n) return j;
    int r = j % (2*n);
    if (r < 0) r += 2*n;
    return min(r, 2*n-1-r);
}

__kernel void gaussian(__global const float *src, __global float *dst,
                       __constant const double *weight, int radius, int n, int stride) {
    int i = get_global_id(0), pos = (i / stride) % n;
    double total = (double)src[i] * weight[0];
    // SciPy accumulates symmetric pairs in double, rounding once per axis.
    for (int d = radius; d > 0; --d) {
        int left = i + (reflect_index(pos-d, n)-pos) * stride;
        int right = i + (reflect_index(pos+d, n)-pos) * stride;
        total += ((double)src[left] + (double)src[right]) * weight[d];
    }
    dst[i] = (float)total;
}

// The host packs one parameter row per record.
#define BASE 0
#define SOFT 1
#define ACUTANCE 2
#define SCALE 3
#define INTERACTION 4
#define GRAY 5
#define SLOPE 6
#define GRAIN_TONE 7
#define LOW_SCALE 8
#define HIGH_SCALE 9
#define PARAMS 10

__kernel void shape_layers(__global float *layer, __global const float *fine,
                           __global float *wide, __constant const float *params, int pixels,
                           float inverse_capacity, float dye, float detail, float micro) {
    int i = get_global_id(0);
    __constant const float *p = params + PARAMS * (i / pixels);
    float a = layer[i], edge = a - wide[i];
    float d = a + p[SOFT] * (fine[i] - a) + p[ACUTANCE] * edge;
    if (detail != 0.f || dye != 0.f) {
        float x = clamp((a - p[BASE]) * inverse_capacity, 0.f, 1.f);
        if (detail > 0.f)
            d += detail * (4.f * x * (1.f - x)) * edge;
        else if (detail < 0.f)
            d += -detail * (wide[i] - d);
        d += dye * (.55f + .45f * x) * (wide[i] - d);
    }
    if (micro != 0.f) {
        float delta = wide[i] - p[GRAY];
        float t = fmin(1.f, 1.5f * fmax(-delta * p[LOW_SCALE], delta * p[HIGH_SCALE]));
        float weight = 1.f - 2.f * t*t*(3.f - 2.f*t);
        float band = fine[i] - wide[i], limit = 10.f * band;
        d += quotient(micro * weight * band, 1.f + limit * limit);
    }
    layer[i] = d;
    wide[i] = quotient(edge, p[SCALE]);
}

__kernel void couple(__global float *layer, __global const float *edges,
                     __constant const float *params, int pixels, float capacity) {
    int i = get_global_id(0);
    __constant const float *p = params + PARAMS * (i / pixels);
    float other = .5f * (edges[(i+pixels) % (3*pixels)] + edges[(i+2*pixels) % (3*pixels)]);
    float delta = p[INTERACTION] * (other - edges[i]);
    float x = clamp(quotient(layer[i] - p[BASE], capacity), 0.f, 1.f);
    layer[i] += clamp(delta, -.025f, .025f) * (4.f * x * (1.f - x));
}

__kernel void speeds(__global const float *layer, __global const float *noise,
                     __global const float *table, __global float *variation,
                     __constant const float *params, int pixels, float scale) {
    int i = get_global_id(0);
    float d = layer[i] - params[PARAMS * (i / pixels) + BASE];
    int index = convert_int_rte(clamp(d * scale, 0.f, 8192.f));
    variation[i] = (.28f * noise[pixels+i] + .96f * noise[i % pixels]) * table[index];
}

__kernel void classic(__global const float *layer, __global const float *noise,
                      __global const float *table, __global float *variation,
                      __constant const float *params, int pixels, float capacity, int count) {
    int i = get_global_id(0);
    float d = layer[i] - params[PARAMS * (i / pixels) + BASE];
    float p = clamp(quotient(d, capacity), 0.f, 1.f);
    if (count > 1100) {
        float mixed = .96f * noise[i % pixels] + .28f * noise[pixels+i];
        float variance = quotient(p * (1.f - p), (float)count);
        variation[i] = mixed * capacity * (float)sqrt((double)variance);
    } else {
        __global const ushort *q = (__global const ushort *)noise;
        int offset = convert_int_rte(p * 2048.f) * 4096;
        variation[i] = .96f * table[offset + q[i % pixels]] + .28f * table[offset + q[pixels+i]];
    }
}

// Use the untouched developed densities for every speed population.
__kernel void modulate_grain(__global const float *layer, __global float *variation,
                             __global const float *field, __constant const float *params,
                             int pixels, int has_field) {
    int i = get_global_id(0);
    __constant const float *p = params + PARAMS * (i / pixels);
    float gain = 1.f + clamp((layer[i] - p[GRAY]) * p[GRAIN_TONE], -.9f, .9f);
    if (has_field) gain *= field[i % pixels];
    variation[i] *= gain;
}

__kernel void accumulate(__global const float *source, __global const float *cloud,
                         __global float *out, float amount) {
    int i = get_global_id(0);
    out[i] = source[i] + amount * cloud[i];
}

__kernel void scan(__global const float *layer, __global const float *lut, __global float *out,
                   __constant const float *params, int pixels, int mode, float contrast, float scale) {
    int i = get_global_id(0), c = i / pixels;
    __constant const float *p = params + PARAMS * c;
    float v;
    if (mode == 0) {
        float balanced = quotient(layer[i] - p[GRAY], p[SLOPE]);
        v = interpolate(lut, (balanced * contrast + 2.f) * scale, 16383);
    } else {
        float depth = mode == 2 ? fmax(1.f + quotient(layer[i] - p[GRAY], p[SLOPE]), 0.f)
                                : quotient(fmax(layer[i] - p[BASE], 0.f), p[SLOPE]);
        v = .001f + .992f * pow(.18f, depth);
    }
    out[(i % pixels) * (get_global_size(0) / pixels) + c] = v;
}
