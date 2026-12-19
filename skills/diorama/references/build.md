# 建模和运行

准备 Python 3.9+、[Sculta CLI](https://github.com/wrong-nebula/sculta) 和 [Blender](https://www.blender.org/download/)。外层 Python 脚本只用标准库。命令行通过 PATH 或 `~/.local/bin/sculta` 调用 Sculta，通过 PATH 或 macOS 的 Blender.app 调用 Blender，也可指定环境变量 `SCULTA` 和 `BLENDER`。渲染使用 Blender 5.2+。若只需要几何，可省去 Blender。脚本在独立后台进程中工作，不修改已打开的 Blender 文件。选择新的输出目录保留每次结果。

以下命令在这栋建筑的工作目录下执行。把 S 设成技能实际目录。

```sh
S="$HOME/.agents/skills/diorama"
python3 "$S/scripts/build.py" house.sculta massing --geometry-only
python3 "$S/scripts/build.py" house.sculta preview --size 720 --samples 16
python3 "$S/scripts/build.py" house.sculta final --size 2048 --samples 192 --azimuth -32 --elevation 26 --review
```

## 写源文件

用 `units("m")` 开始。优先使用自包含的源文件。每个可修改的构件独立命名，临时刀具体和原型加下划线。只在结构确实连续时合并实体。用 `group("observed/windows")` 等路径组织层级，在 GLB 和 Blender 中可单独选择。将重复构件用 `inst` 放到已核对的坐标。每种材质使用唯一名称并复用同一组参数。

下面演示一个窗洞的写法，数值只用于演示。墙面正面为 Y = −0.12 m。切刀从两侧穿透，玻璃嵌入边框，窗台伸出墙面。

```sculta
units("m")
_open = box(1.5,0.5,1.6,at=(0,0,1.8))
wall = box(4,0.24,3.1,z0=0) | cut(_open) | mat("plaster_lime",color=(0.86,0.83,0.76),roughness=0.79) | group("observed/shell")
frame = box(1.52,0.13,1.62,at=(0,-0.04,1.8)) | cut(box(1.36,0.3,1.46,at=(0,0,1.8))) | mat("paint_iron",color=(0.16,0.19,0.2),roughness=0.34) | group("observed/windows")
pane = box(1.38,0.016,1.48,at=(0,-0.03,1.8)) | mat("glass_clear",color=(0.84,0.92,0.96),transmission=0.88,roughness=0.066) | group("observed/windows")
sill = box(1.7,0.34,0.08,at=(0,-0.14,0.97)) | mat("stone_sill",color=(0.7,0.67,0.6),roughness=0.65) | group("inferred/windows")
clearance(frame,pane)
```

- 墙体用有厚度的板、带孔轮廓或切洞，窗后放有进深的暗面、内墙或可信的室内体块，让玻璃有东西可透。用截面挤出、放样或 `sheet` 处理坡顶、弧面与异形墙。沿坡面排瓦和檩条，避免用贴图代替主要轮廓。
- 结构收口、首层落地、雨棚支承和栏杆连接都要检查。相贴的独立零件可以保留背对背接触面，检查同向重面和可见缝隙。用 `clearance(a,b)` 核对关键间距。严格导出只验证各实体，无法证明建筑整体符合实拍。
- 底座体现切下的一小块场地，露出侧面和一圈收边。根据现场加入路缘、门前铺装、矮植被或地形，用门、踏步或路桩提供尺度。让主立面保持可见。建筑和底座用同一真实比例，缩微感可由边界、俯角和阴影得到。

## 材质与机位

Sculta 的 `color` 按 sRGB 0 到 1 输入。用实物材质设定 `roughness`。油漆、木材、石材的 `metallic` 为 0，裸露金属为 1。玻璃用薄实体和明确的 `transmission`，不要只降低 alpha。发光物体用 `emissive` 和适量 `emissive_strength`。材质名前缀 `plaster_`、`stone_`、`concrete_`、`soil_`、`wood_`、`metal_`、`paint_`、`grass_`、`tile_` 控制 Blender 程序纹理尺度与凹凸。木纹默认沿 X，方向不同的木构件另改映射。玻璃和水分别用 `glass_`、`water_`。程序纹理按世界坐标生成，整栋模型移动前可改为共同空物体坐标。贴图资产需要另做 UV 和材质检查。

相机方位 0° 对着正面，从 −Y 看向原点，负角度能看到左立面。调整 `--azimuth`、`--elevation`、`--sun`（主光方位）和 `--exposure`（曝光档数）。脚本自动取景，添加阳光、柔光箱、反射条灯和接影面。检查高光有无过曝、暗部是否死黑、金属与玻璃是否有环境反射。需要夜景、特殊构图或更丰富的材质时，把技能的整个 `scripts/` 复制到项目目录，针对建筑修改后重跑。若驱动异常用 `--device CPU`。窄小构件倒角出错时用 `--no-bevel` 并针对性建倒角。

## 验证

`model.sculta` 是脚本副本。使用 `load()` 时要另存依赖和相对路径。`quad.png` 是 Sculta 检查图。`model.glb` 是严格模式整场导出。`model.blend` 保留相机、程序材质、倒角和灯光。`hero.png` 为 Cycles 主图。带 `--review` 时还输出 `review/material.png` 和 `review/wire.png`。打开图像检查，材质检查图只显示基础色。

查看 `settings.json`、`metrics.json`、`qa.json`、`sculta.json` 和 `blender.log`。统计只含模型和底座，排除摄影棚。在 `qa.json` 中查看 `scope`。内置检查不会检测浮空、重面和 UV 等，详见 `skipped`。安装了 `blender-asset-qa` 时可使用其 render 检查。大型模型若跳过部分项目，应分组复核，保留连接件。设置 `DIORAMA_QA=builtin` 可强制使用内置检查。实例不一定出现在 Sculta 的命名实体清单中，复核 GLB 节点与导入数量。检查脚本返回值及报告，失败时已有图只供定位，修正源文件后换输出目录重跑。
