# /diorama

从一张或多张照片复原建筑，做成可以转到背面查看的 3D 微缩模型。Codex 负责读图、选取对应点、推断遮挡和编写模型。Sculta 生成实体，Blender Cycles 处理 PBR 材质、灯光和反射。

A Codex skill for building editable architectural miniatures from photos. It records which parts are visible, inferred or imagined.

[下载技能包](https://github.com/largish/diorama/releases/latest/download/diorama.zip) · [建模流程](skills/diorama/SKILL.md) · [售花亭源文件](examples/kiosk.sculta)

## 巷里小楼

两张照片里都能看到三台空调并排挂在窗下。正面照能看清木窗、铁花和外机，右前方的照片补上了侧窗和屋顶栏杆。模型只取左边这栋窄楼。院墙挡住的首层入口和没有拍到的背面按估算补全。

<table>
  <tr>
    <th width="43%">实拍 · 右前方</th>
    <th width="57%">模型 · 日景</th>
  </tr>
  <tr>
    <td><img src="examples/laneway/side.webp" alt="从右前方仰拍的窄楼，侧墙有铁栏窗，前方是院墙和绿篱"></td>
    <td><img src="examples/laneway/day.webp" alt="小楼日景模型，展示屋顶平台、外墙管线和补全的首层"></td>
  </tr>
  <tr>
    <th>实拍 · 正面</th>
    <th>模型 · 暮色</th>
  </tr>
  <tr>
    <td><img src="examples/laneway/front.webp" alt="小楼正面，能看到青绿色窗帘、三台空调和外推木窗"></td>
    <td><img src="examples/laneway/dusk.webp" alt="同一栋小楼在暮色中的渲染，灯光透过木窗和铁花"></td>
  </tr>
</table>

[放大看木窗和空调](examples/laneway/casements.webp) · [放大看铁花和瓦檐](examples/laneway/ironwork.webp)

## 街角拉面店

参考图上半幅是水彩画，下半幅是同一视角的实拍。用实拍确定两面木格窗、转角招牌和台阶的位置，再对照水彩画补足门帘花纹与彩凳。屋顶排风口和后门按推测补全。店招照着字形重画，海报和看不清的小字用作示意。

<table>
  <tr>
    <th width="50%">参考图 · 水彩与实拍</th>
    <th width="50%">模型 · 日景与暮色</th>
  </tr>
  <tr>
    <td><img src="examples/ramen/reference.webp" alt="街角拉面店的水彩与实拍合图，保留右下角原水印"></td>
    <td><img src="examples/ramen/day.webp" alt="白天的拉面店微缩模型，可见两面木格窗、红灯笼和彩凳"><br><img src="examples/ramen/dusk.webp" alt="暮色下的同一模型，招牌亮起，窗格透出暖光"></td>
  </tr>
</table>

[从接近实拍的角度看模型](examples/ramen/matched.webp) · [日景大图](examples/ramen/day.webp) · [暮色大图](examples/ramen/dusk.webp)

## 使用

在 [Codex 桌面端的斜杠菜单](https://learn.chatgpt.com/docs/reference/slash-commands)中输入 `/diorama`，选中技能，附上建筑照片。多栋楼同框时说明目标。已知尺寸可以直接写在指令里。

```text
/diorama 还原左边那栋楼。门洞宽 1.2 米，保留旧墙和铁花窗，做一张日景和一张暮色图。
```

在 [Codex CLI 或 IDE](https://developers.openai.com/codex/skills/) 中用 `$diorama`，也可以通过 `/skills` 选择。只有一张正面照时，背墙和进深需要推测。再附一张能看清同一墙角的侧面照，有助于核对比例。没有实测尺寸时，模型只表示估算比例。

## 安装

将技能包里的 `diorama` 文件夹放入 `~/.agents/skills/`。安装后应能看到 `~/.agents/skills/diorama/SKILL.md`。也可以用 Git 和 Python 从仓库复制技能，已存在的同名目录会保留。

```sh
git clone https://github.com/largish/diorama.git
cd diorama
python3 -c 'from pathlib import Path; from shutil import copytree; copytree("skills/diorama", Path.home()/".agents/skills/diorama")'
```

如果菜单没有刷新，重新打开 Codex。只在某个项目内使用时，把该目录放到项目的 `.agents/skills/` 即可。

### 本地工具

- Python 3.9 或更高版本。外层脚本只使用标准库。
- [Sculta CLI](https://github.com/wrong-nebula/sculta) 用于建模、几何检查和 GLB 导出，本项目用 0.4.7 测试。
- [Blender](https://www.blender.org/download/) 5.2 或更高版本用于相机拟合、渲染和模型复核，本项目用 5.3.0 测试。只导出几何时可省略。

将可执行文件放在 PATH 中，或用环境变量 `SCULTA` 和 `BLENDER` 指向可执行文件。脚本也会查找 `~/.local/bin/sculta` 和 macOS 的 Blender.app。安装其他建模技能属于可选项。

## 试跑

<img src="examples/kiosk.webp" width="480" alt="青绿色售花亭微缩模型，带条纹雨篷、玻璃窗和盆花">

仓库附带一个虚构的售花亭，供检查本地建模和渲染环境。

在仓库根目录运行。每次构建都使用新的输出目录。

```sh
python3 skills/diorama/scripts/build.py examples/kiosk.sculta build/geometry --geometry-only
python3 skills/diorama/scripts/build.py examples/kiosk.sculta build/kiosk --size 1200 --samples 72 --azimuth 28 --elevation 21 --sun -25 --review
```

`build.py` 的输入是 Sculta 源文件。处理照片时，先通过技能让能查看图片的智能体建立这份源文件。它会把实见构件、规律推断、无实拍依据的补全和场景布置分组记录。可查阅[立面校正](skills/diorama/references/measure.md)、[开间补全](skills/diorama/references/bays.md)、[机位复核](skills/diorama/references/match.md)和[材质设置](skills/diorama/references/build.md)。

| 文件 | 内容 |
| --- | --- |
| `model.sculta`、`model.glb` | 可修改的几何源文件和带基础材质的通用模型 |
| `model.blend`、`hero.png` | 带程序材质、灯光和相机的场景及主图 |
| `quad.png`、`review/` | 几何预览和六个角度的材质、线框检查图 |
| `sculta.json`、`qa.json`、`metrics.json` | 独立实体检查、Blender 检查范围和统计 |

内置检查会检查网格边界、退化面和法线等。它不会判断构件是否悬空或两处表面是否重叠。请查看 `qa.json` 中的 `scope` 与 `skipped`，结合图像复核。已安装 `blender-asset-qa` 时，脚本可使用其额外检查。可用 `DIORAMA_QA=builtin` 只运行内置检查。

运行 `python3 -m unittest discover -s tests -v` 可验证立面校正、遮挡开间推断和输出保护。

## 许可

技能、脚本和售花亭示例采用 [MIT 许可](LICENSE)。Sculta、Blender 和其他可选工具需单独安装，沿用各自的许可证。

小楼的两张照片和拉面店的参考图由使用者提供，版权归各自权利人所有，不在上述 MIT 许可范围内。拉面店合图保留了原图中的小红书水印。
