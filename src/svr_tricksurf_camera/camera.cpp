#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <cstring>
#include <string>
#include "../tricksurf/camera_api.h"
#include "mathlib/vector.h"
#include "toolframework/itooldictionary.h"
#include "toolframework/itoolsystem.h"
#include "eiface.h"
#include "toolframework/ienginetool.h"

namespace
{
IEngineTool *engine;
IVEngineServer *server;
Vector last_eye;
bool has_eye;
TrickSurfView read_view;
bool initialized;
int clip_fov;
class Camera final : public IToolSystem
{
  public:
    const char *GetToolName() override
    {
        return "SVR TrickSurf";
    }
    bool Init() override
    {
        initialized = true;
        return true;
    }
    void Shutdown() override
    {
        initialized = false;
        read_view = nullptr;
        clip_fov = 0;
    }
    bool ServerInit(CreateInterfaceFn) override
    {
        return true;
    }
    bool ClientInit(CreateInterfaceFn) override
    {
        return true;
    }
    void ServerShutdown() override
    {
    }
    void ClientShutdown() override
    {
    }
    bool CanQuit() override
    {
        return true;
    }
    void PostMessage(HTOOLHANDLE, KeyValues *) override
    {
    }
    void Think(bool) override
    {
    }
    void ServerLevelInitPreEntity() override
    {
    }
    void ServerLevelInitPostEntity() override
    {
    }
    void ServerLevelShutdownPreEntity() override
    {
    }
    void ServerLevelShutdownPostEntity() override
    {
    }
    void ServerFrameUpdatePreEntityThink() override
    {
    }
    void ServerFrameUpdatePostEntityThink() override
    {
    }
    void ServerPreClientUpdate() override
    {
    }
    void ServerPreSetupVisibility() override
    {
        if (has_eye && server)
            server->AddOriginToPVS(last_eye);
    }
    const char *GetEntityData(const char *data) override
    {
        return data;
    }
    void ClientLevelInitPreEntity() override
    {
    }
    void ClientLevelInitPostEntity() override
    {
    }
    void ClientLevelShutdownPreEntity() override
    {
        has_eye = false;
    }
    void ClientLevelShutdownPostEntity() override
    {
    }
    void ClientPreRender() override
    {
    }
    void ClientPostRender() override
    {
    }
    void AdjustEngineViewport(int &, int &, int &, int &) override
    {
    }
    bool SetupEngineView(Vector &origin, QAngle &angles, float &fov) override
    {
        has_eye = read_view && read_view(&origin.x, &angles.x);
        if (has_eye)
        {
            last_eye = origin;
            if (clip_fov)
                fov = float(clip_fov);
        }
        return has_eye;
    }
    bool SetupAudioState(AudioState_t &) override
    {
        return false;
    }
    bool ShouldGameRenderView() override
    {
        return true;
    }
    bool IsThirdPersonCamera() override
    {
        return false;
    }
    bool IsToolRecording() override
    {
        return false;
    }
    IMaterialProxy *LookupProxy(const char *) override
    {
        return nullptr;
    }
    void OnToolActivate() override
    {
    }
    void OnToolDeactivate() override
    {
    }
    bool TrapKey(ButtonCode_t, bool) override
    {
        return false;
    }
    bool GetSoundSpatialization(int, int, SpatializationInfo_t &) override
    {
        return false;
    }
    void RenderFrameBegin() override
    {
    }
    void RenderFrameEnd() override
    {
    }
    void HostRunFrameBegin() override
    {
    }
    void HostRunFrameEnd() override
    {
    }
    void VGui_PreRender(int) override
    {
    }
    void VGui_PostRender(int) override
    {
    }
    void VGui_PreSimulate() override
    {
    }
    void VGui_PostSimulate() override
    {
    }
} camera;

class Dictionary final : public CBaseAppSystem<IToolDictionary>
{
  public:
    bool Connect(CreateInterfaceFn factory) override
    {
        server = static_cast<IVEngineServer *>(factory(INTERFACEVERSION_VENGINESERVER, nullptr));
        engine = static_cast<IEngineTool *>(factory(VENGINETOOL_INTERFACE_VERSION, nullptr));
        return engine != nullptr;
    }
    void Disconnect() override
    {
        engine = nullptr;
        server = nullptr;
    }
    void CreateTools() override
    {
    }
    int GetToolCount() const override
    {
        return 1;
    }
    IToolSystem *GetTool(int i) override
    {
        return i == 0 ? &camera : nullptr;
    }
} dictionary;

bool valid_map(const char *name)
{
    const std::string bsp = std::string("maps/") + name + ".bsp";
    return engine->IsMapValid(bsp.c_str());
}
const char *current_map()
{
    return engine->GetCurrentMap();
}
bool in_game()
{
    return engine->IsInGame();
}
const TrickSurfCamera api{valid_map, current_map, in_game};
} // namespace

extern "C" __declspec(dllexport) void *CreateInterface(const char *name, int *status)
{
    bool found = std::strcmp(name, VTOOLDICTIONARY_INTERFACE_VERSION) == 0;
    if (status)
        *status = found ? IFACE_OK : IFACE_FAILED;
    return found ? &dictionary : nullptr;
}
extern "C" __declspec(dllexport) const TrickSurfCamera *svr_connect_camera(TrickSurfView view)
{
    if (!initialized || !engine)
        return nullptr;
    for (int i = 0; i < engine->GetToolCount(); ++i)
    {
        if (engine->GetToolSystem(i) == &camera)
        {
            engine->SwitchToTool(i);
            read_view = view;
            return &api;
        }
    }
    return nullptr;
}

extern "C" __declspec(dllexport) void svr_set_camera_fov(int degrees)
{
    clip_fov = degrees;
}
