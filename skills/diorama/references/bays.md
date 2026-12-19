# 补齐等距开间

只处理同一立面、同一高度、同一种定位点，例如同排窗洞的窗台中点。先从其他角度、檐下支架或上下层对齐关系确认遮挡区有几格。不要跨入口、转角或变宽的开间拟合。格数不明时保留备选方案。

下面的模拟数据用 5 个窗台中点演示。将这段内容存为 `marks.json`。遮挡的 C 要显式标为 `null`。

```json
{"planes":{"front":{"width":10,"height":6,"scale":"estimated","views":[
  {"photo":"A.jpg","quad":[[100,100],[600,100],[600,400],[100,400]],
   "points":{"A":[150,340],"B":[250,340],"C":null,"D":[450,340],"E":[550,340]}}
]}}}
```

把从左到右的每一格列入 `row.json`，名称与[立面测量](measure.md)输出一致。用现场测量或像素选点误差估算 `tolerance_m`。

```json
{"plane":"front","axes":["A","B","C","D","E"],"tolerance_m":0.08}
```

在项目目录运行，S 指向实际安装的技能目录。

```sh
S="$HOME/.agents/skills/diorama"
python3 "$S/scripts/measure.py" marks.json -o measured.json
python3 "$S/scripts/bays.py" measured.json row.json -o fitted.json
```

脚本保留可见点坐标。它用至少三个可见点按格序拟合水平间距和平均高度。视图间偏差、分段间距与拟合间距之差、可见点高差或拟合残差超过容差时，复查原图或拆分行。脚本把容差上限设为拟合间距的 8%。这只是筛查标准。所有点都须在标定矩形内。

本例推断 C 在 `[5,1.2]` 米处。内插标为 `medium`。若其他照片支持端部还有一格，可在 `row.json` 加 `"allow_extrapolation":true`。每端最多外推一格，标为 `low`。这些标签表示推断依据的相对强弱，不代表实测精度。另查洞口宽高、墙角净距和窗间墙宽。

下面的 Python 代码生成 Sculta 窗台实例。示例假定墙外表面在 y=0、朝向负 Y，窗台顶面与标记点等高。按项目调整坐标原点、尺寸和材料。把结果并入主模型，保留原始测量文件。

```python
import json
from pathlib import Path
points = json.loads(Path("fitted.json").read_text())["points"]
print('_sill = box(1.25,0.24,0.08) | mat("stone_sill",color=(0.65,0.62,0.58),roughness=0.62)')
for status in ("observed", "inferred"):
    at = [(x, -0.08, z-0.04) for p in points.values()
          if p["status"] == status for x, z in [p["xz_m"]]]
    if at:
        print(f'inst(_sill,at={at},name="{status}_sill",group="{status}/sills")')
```
