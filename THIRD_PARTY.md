# 上游参考与第三方许可

KiboLite 的原创代码使用根目录 [LICENSE](LICENSE) 中的 MIT 许可证。下列上游版权和许可通知继续适用于对应参考、改写或复用的部分。

## AzurLua-KIBO

采集模块的游戏字段路径和提示列表枚举方式参考并适配自：

- 项目：<https://github.com/ZhuiLanMin/AzurLua-KIBO>
- 参考文件：[`kibo.hudrange-0.5.29/main.lua`](https://github.com/ZhuiLanMin/AzurLua-KIBO/blob/main/kibo.hudrange-0.5.29/main.lua)
- 上游许可：<https://github.com/ZhuiLanMin/AzurLua-KIBO/blob/main/LICENSE>

本项目没有引入该项目的地图底图、地图投影数据、传送点资料或其他游戏素材。它们不因代码采用 MIT 许可而自动获得相同授权；该项目的独立素材说明见其 [NOTICE.md](https://github.com/ZhuiLanMin/AzurLua-KIBO/blob/main/NOTICE.md)。

```text
MIT License

Copyright (c) 2026 AzurLua-KIBO contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## AzurLua

模块清单、生命周期、配置和状态输出接口参考 AzurLua 文档与源码：

- 项目：<https://github.com/horizon8964/AzurLua>
- [模块 API](https://github.com/horizon8964/AzurLua/blob/main/docs/MODULE-API.md)
- [配置 UI API](https://github.com/horizon8964/AzurLua/blob/main/docs/MOD-CONFIG-UI.md)
- [Lua 运行时](https://github.com/horizon8964/AzurLua/blob/main/runtime/bootstrap.lua)
- [上游许可](https://github.com/horizon8964/AzurLua/blob/main/LICENSE)

AzurLua 是单独安装的运行时依赖。本仓库不打包它的加载器、DLL、Lua 引擎、MinHook 或安装器；这些组件及其第三方依赖保留各自的许可。

```text
MIT License

Copyright (c) 2026 horizon8964

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Python、Tkinter 与游戏名称

桌面查看器只使用 Python 标准库，包括 Tkinter；本仓库不再分发 Python 或 Tcl/Tk。请使用其官方发行版并遵守对应许可。

《蓝色星原：旅谣》及 Azur Promilia 等名称用于说明兼容目标，属于各自权利人。本项目为非官方项目，不提供游戏资源、官方标志或官方背书。
