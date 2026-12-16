"""One offscreen OpenGL context per viewport. All GL objects live on the GUI thread."""
from math import cos, radians, sin, tan

from PySide6.QtGui import QImage, QOffscreenSurface, QOpenGLContext, QSurfaceFormat
from PySide6.QtOpenGL import (
    QOpenGLBuffer, QOpenGLFramebufferObject, QOpenGLShader, QOpenGLShaderProgram,
    QOpenGLTexture, QOpenGLVertexArrayObject,
)

from tricksurf.surfaces import SKY_MATERIAL


VERTEX = """#version 330 core
layout(location=0) in vec3 position;
layout(location=1) in vec2 uv;
layout(location=2) in vec2 lm;
layout(location=3) in vec3 light;
layout(location=4) in vec3 normal;
layout(location=5) in float weight;

uniform vec3 eye, forward, rightAxis, upAxis;
uniform vec2 focal, pixelOffset;
uniform int mode;
out vec2 texCoord, lightCoord;
out vec3 vertexLight, direction, worldNormal;
out float mixWeight;

void main() {
    if (mode == 2) {
        // A single far-plane triangle fills any space outside the level.
        vec2 p = vec2(gl_VertexID == 1 ? 3. : -1., gl_VertexID == 2 ? 3. : -1.);
        vec2 ray = (p - pixelOffset) / focal;
        direction = forward + ray.x*rightAxis + ray.y*upAxis;
        gl_Position = vec4(p, 1., 1.);
        return;
    }
    direction = position - eye;
    float z = dot(direction, forward);
    vec2 screen = vec2(dot(direction, rightAxis), dot(direction, upAxis));
    // Positive forward, near plane 2 Hammer units, far plane at infinity.
    // CS:S/D3D9 centers pixel zero at the origin. GL uses (0.5, 0.5).
    gl_Position = vec4(screen * focal + pixelOffset*z, z - 4., z);
    texCoord = uv;
    lightCoord = lm;
    vertexLight = light;
    worldNormal = normal;
    mixWeight = weight;
}
"""

FRAGMENT = """#version 330 core
uniform sampler2D baseMap, lightMap, secondMap;
uniform sampler2D skyR, skyL, skyB, skyF, skyU, skyD;
uniform sampler2D detailMap, envMap, bumpMap, maskMap;
uniform vec4 layers;
uniform vec2 detailParams;
uniform float exposure;
uniform vec3 fogRange, fogColor, transformS, transformT, reflection, forward;
uniform vec4 tint, effects;
uniform int mode, blendTexture, translucent;

in vec2 texCoord, lightCoord;
in vec3 vertexLight, direction, worldNormal;
in float mixWeight;
out vec4 pixel;

vec3 sky(vec3 v) {
    vec3 a = abs(v);
    if (a.z >= max(a.x, a.y)) {
        if (v.z > 0.) return texture(skyU, .5 + .5 * vec2(-v.y,v.x)/a.z).rgb;
        return texture(skyD, .5 + .5 * vec2(-v.y,-v.x)/a.z).rgb;
    }
    if (a.x >= a.y) {
        if (v.x > 0.) return texture(skyR, .5 + .5 * vec2(-v.y,-v.z)/a.x).rgb;
        return texture(skyL, .5 + .5 * vec2(v.y,-v.z)/a.x).rgb;
    }
    if (v.y > 0.) return texture(skyB, .5 + .5 * vec2(v.x,-v.z)/a.y).rgb;
    return texture(skyF, .5 + .5 * vec2(-v.x,-v.z)/a.y).rgb;
}

vec3 reflectColor(vec3 v) {
    if (layers.y == 0.) return sky(v);
    vec3 a = abs(v);
    float side;
    vec2 uv;
    if (a.z >= max(a.x, a.y)) {
        side = v.z > 0. ? 4. : 5.;
        uv = vec2(-v.y, sign(v.z)*v.x)/a.z;
    } else if (a.x >= a.y) {
        side = v.x > 0. ? 0. : 1.;
        uv = vec2(-sign(v.x)*v.y,-v.z)/a.x;
    } else {
        side = v.y > 0. ? 2. : 3.;
        uv = vec2(sign(v.y)*v.x,-v.z)/a.y;
    }
    float border = .5 / float(textureSize(envMap, 0).x);
    vec2 st = clamp(.5*uv+.5, border, 1.-border);
    return textureLod(envMap, vec2(st.x,(st.y+side)/6.), 0.).rgb;
}

void main() {
    if (mode != 0) {
        pixel = vec4(sky(direction)*exposure, 1.);
        return;
    }
    vec3 st = vec3(texCoord, 1.);
    vec4 base = texture(baseMap, vec2(dot(st, transformS), dot(st, transformT)));
    if (blendTexture != 0) base = mix(base, texture(secondMap, texCoord), mixWeight);
    if (base.a < effects.x) discard;
    if (layers.x != 0.) {
        vec3 pattern = texture(detailMap, texCoord * detailParams.x).rgb;
        base.rgb *= max(vec3(0.), mix(vec3(1.), 2.*pattern, detailParams.y));
    }
    vec3 baked = 2. * texture(lightMap, lightCoord).rgb * vertexLight;
    vec3 lighting = mix(baked, vec3(1.), max(effects.y, effects.z*base.a));
    vec3 rgb = base.rgb * tint.rgb * lighting;
    if (any(greaterThan(reflection,vec3(0)))) {
        vec3 view = normalize(direction);
        vec3 n = normalize(worldNormal);
        if (layers.z != 0.) {
            vec3 dx = dFdx(direction), dy = dFdy(direction);
            vec2 tx = dFdx(texCoord), ty = dFdy(texCoord);
            vec3 t = cross(dy, n)*tx.x + cross(n, dx)*ty.x;
            vec3 b = cross(dy, n)*tx.y + cross(n, dx)*ty.y;
            float inv = inversesqrt(max(1e-9, max(dot(t,t),dot(b,b))));
            vec3 bump = texture(bumpMap, texCoord).rgb * 2. - 1.;
            n = normalize(n*bump.z + inv*(bump.x*t + bump.y*b));
        }
        float fresnel = pow(1. - min(1.,abs(dot(n, view))), 4.);
        vec3 spec = reflectColor(reflect(view,n)) * reflection;
        if (layers.w != 0.) spec *= texture(maskMap, texCoord).rgb;
        rgb = effects.w > .5 ? mix(tint.rgb, spec, .3 + .7*fresnel)
                              : rgb + spec * (.08 + .25*fresnel);
    }
    float fog = clamp((dot(direction,forward) - fogRange.x) / (fogRange.y - fogRange.x), 0., fogRange.z);
    float alpha = translucent != 0 ? base.a*tint.a : 1.;
    pixel = vec4(mix(rgb, fogColor, fog)*exposure, alpha);
}
"""


def camera(pose, fov, width, height):
    """The same 4:3 horizontal lens and basis as src/editor/scene.cpp."""
    p, y = radians(pose.pitch), radians(pose.yaw)
    cp, sp, cy, sy = cos(p), sin(p), cos(y), sin(y)
    focal = (4 / 3) / tan(radians(fov or 90) / 2)
    return ((cp*cy, cp*sy, -sp), (sy, -cy, 0.), (sp*cy, sp*sy, cp), (focal*height/width, focal))


def upload(image, clamp=False):
    w, h, pixels = image
    if not (0 < w <= 16384 and 0 < h <= 16384 and len(pixels) == w*h*4):
        raise ValueError('Invalid texture dimensions')
    qimage = QImage(pixels, w, h, QImage.Format_RGBA8888)
    mip = QOpenGLTexture.DontGenerateMipMaps if clamp else QOpenGLTexture.GenerateMipMaps
    tex = QOpenGLTexture(qimage, mip)
    if not tex.isCreated():
        raise RuntimeError('Could not upload map texture')
    tex.setWrapMode(QOpenGLTexture.ClampToEdge if clamp else QOpenGLTexture.Repeat)
    tex.setMinificationFilter(QOpenGLTexture.Linear if clamp else QOpenGLTexture.LinearMipMapLinear)
    tex.setMagnificationFilter(QOpenGLTexture.Linear)
    if not clamp and tex.hasFeature(QOpenGLTexture.AnisotropicFiltering):
        tex.setMaximumAnisotropy(4.)
    return tex


class Renderer:
    """Draw into a Qt framebuffer, then let the existing QPainter compose the HUD."""

    def __init__(self):
        fmt = QSurfaceFormat()
        fmt.setVersion(3, 3)
        fmt.setProfile(QSurfaceFormat.CoreProfile)
        self.context = QOpenGLContext()
        self.context.setFormat(fmt)
        if not self.context.create() or self.context.isOpenGLES() or self.context.format().version() < (3, 3):
            raise RuntimeError('Desktop OpenGL 3.3 is unavailable')
        self.surface = QOffscreenSurface()
        self.surface.setFormat(self.context.format())
        self.surface.create()
        self.current()
        self.gl = self.context.functions()
        self.device = self.gl.glGetString(0x1F01)
        self.target = self.world = self.vao = self.vbo = None
        self.textures = {}
        self.draws = []
        self.program = QOpenGLShaderProgram()
        try:
            for kind, source in ((QOpenGLShader.Vertex, VERTEX), (QOpenGLShader.Fragment, FRAGMENT)):
                if not self.program.addShaderFromSourceCode(kind, source):
                    raise RuntimeError(self.program.log())
            if not self.program.link() or not self.program.bind():
                raise RuntimeError(self.program.log())
            for i, name in enumerate(('baseMap', 'lightMap', 'secondMap', 'skyR', 'skyL', 'skyB', 'skyF', 'skyU', 'skyD',
                                      'detailMap', 'envMap', 'bumpMap', 'maskMap')):
                self.gl.glUniform1i(self.program.uniformLocation(name), i)
            self.uniform = {k: self.program.uniformLocation(k) for k in (
                'mode', 'blendTexture', 'translucent', 'transformS', 'transformT', 'tint', 'reflection',
                'effects', 'layers', 'detailParams', 'fogRange', 'fogColor', 'eye', 'forward', 'rightAxis', 'upAxis', 'focal', 'pixelOffset', 'exposure')}
        finally:
            self.context.doneCurrent()

    def current(self):
        if not self.context.makeCurrent(self.surface):
            raise RuntimeError('OpenGL context lost')

    def _free(self):
        self.world = None
        self.draws.clear()
        for tex in self.textures.values():
            tex.destroy()
        self.textures.clear()
        if self.vao is not None:
            self.vao.destroy()
            self.vao = None
        if self.vbo is not None:
            self.vbo.destroy()
            self.vbo = None

    def release(self):
        if self.context and self.context.makeCurrent(self.surface):
            self._free()
            self.target = self.program = None
            self.context.doneCurrent()
        self.surface.destroy()
        self.context = None

    def install(self, world):
        """Perform GPU uploads outside paintEvent and release the previous map first."""
        self.current()
        try:
            self._free()
            self.program.bind()
            self.vao, self.vbo = QOpenGLVertexArrayObject(), QOpenGLBuffer()
            if not self.vao.create() or not self.vbo.create():
                raise RuntimeError('Could not allocate geometry buffers')
            self.vao.bind()
            self.vbo.bind()
            offset = 0
            batches = world.mesh.batches
            total = sum(buf.nbytes for buf in batches.values())
            if not 0 < total < (1 << 30):
                raise ValueError('Invalid preview buffer size')
            self.vbo.allocate(total)
            for name, buf in batches.items():
                if buf.shape[1] != 14 or len(buf) % 3 or buf.nbytes != 56 * len(buf):
                    raise ValueError('Invalid mesh buffer')
                sky = name == SKY_MATERIAL
                mat = world.materials.get(name)
                if mat is None and not sky:
                    continue
                self.vbo.write(offset, buf.tobytes(), buf.nbytes)
                self.draws.append((bool(mat and mat.transparent), offset // 56, len(buf), mat))
                offset += buf.nbytes
            self.draws.sort(key=lambda draw: draw[0])
            start = 0
            for loc, size in enumerate((3, 2, 2, 3, 3, 1)):
                self.program.enableAttributeArray(loc)
                self.program.setAttributeBuffer(loc, 0x1406, start, size, 56)
                start += 4 * size
            self.vao.release()
            self.textures[''] = upload((1, 1, bytes([255]*4)))
            self.textures[None] = upload((1, 1, bytes([101, 144, 178, 255])), True)
            atlas = world.mesh.lightmap
            self.textures['#light'] = upload((atlas.shape[1], atlas.shape[0], atlas.tobytes()), True)
            for key, image in world.images.items():
                self.textures[key] = upload(image, key in world.sky)
            if self.gl.glGetError():
                raise RuntimeError('OpenGL could not upload this map')
            self.world = world
        except Exception:
            self._free()
            raise
        finally:
            self.context.doneCurrent()

    def draw(self, pose, fov, width, height):
        self.current()
        try:
            if self.target is None or (self.target.width(), self.target.height()) != (width, height):
                self.target = QOpenGLFramebufferObject(width, height, QOpenGLFramebufferObject.CombinedDepthStencil)
            if not self.world or not self.target.bind() or not self.program.bind():
                raise RuntimeError('Map framebuffer unavailable')
            gl, u = self.gl, self.uniform
            self.vao.bind()
            gl.glViewport(0, 0, width, height)
            gl.glDepthMask(1)
            gl.glClear(0x4100)
            gl.glDisable(0x0BE2)  # BLEND
            gl.glDisable(0x0B71)  # DEPTH_TEST
            forward, right, up, focal = camera(pose, fov, width, height)
            gl.glUniform3f(u['eye'], *pose.eye)
            gl.glUniform3f(u['forward'], *forward)
            gl.glUniform3f(u['rightAxis'], *right)
            gl.glUniform3f(u['upAxis'], *up)
            gl.glUniform2f(u['focal'], *focal)
            gl.glUniform2f(u['pixelOffset'], 1./width, -1./height)
            gl.glUniform1f(u['exposure'], self.world.exposure)
            gl.glUniform3f(u['fogRange'], *self.world.fog[0])
            gl.glUniform3f(u['fogColor'], *self.world.fog[1])
            for i, key in enumerate(self.world.sky, 3):
                self.textures[key or None].bind(i)
            self.textures['#light'].bind(1)
            gl.glUniform1i(u['mode'], 2)
            gl.glDrawArrays(4, 0, 3)
            gl.glEnable(0x0B71)
            blending = False
            for transparent, start, count, mat in self.draws:
                gl.glUniform1i(u['mode'], int(mat is None))
                if mat is not None:
                    if transparent:
                        if not blending:
                            gl.glDepthMask(0)
                            gl.glEnable(0x0BE2)
                            blending = True
                        if mat.modulate:
                            gl.glBlendFuncSeparate(0x0306, 0x0300, 0, 1)  # DST_COLOR, SRC_COLOR
                        else:
                            gl.glBlendFuncSeparate(0x0302, 1 if mat.additive else 0x0303, 0, 1)
                    gl.glUniform1i(u['translucent'], int(transparent))
                    gl.glUniform1i(u['blendTexture'], int(bool(mat.second)))
                    gl.glUniform3f(u['transformS'], *mat.transform[0])
                    gl.glUniform3f(u['transformT'], *mat.transform[1])
                    gl.glUniform3f(u['reflection'], *mat.reflection)
                    gl.glUniform4f(u['effects'], *mat.effects)
                    gl.glUniform4f(u['tint'], *mat.tint)
                    maps = (mat.detail, mat.environment, mat.bump, mat.mask)
                    flags = tuple(float(bool(k) and k in self.textures) for k in maps)
                    gl.glUniform4f(u['layers'], *flags)
                    gl.glUniform2f(u['detailParams'], *mat.detail_params)
                    for i, key in enumerate(maps, 9):
                        if key and key in self.textures:
                            self.textures[key].bind(i)
                    self.textures[mat.base].bind(0)
                    if mat.second:
                        self.textures[mat.second].bind(2)
                gl.glDrawArrays(4, start, count)
            self.vao.release()
            result = self.target.toImage()
            if result.isNull() or gl.glGetError():
                raise RuntimeError('OpenGL frame readback failed')
            return result
        finally:
            self.context.doneCurrent()
