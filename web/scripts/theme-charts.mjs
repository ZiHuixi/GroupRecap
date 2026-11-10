import { use } from 'echarts/core'
import { BarChart, LineChart, PieChart, ScatterChart, GraphChart, HeatmapChart, RadarChart, TreemapChart, SankeyChart, GaugeChart } from 'echarts/charts'
import { PolarComponent, GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, VisualMapComponent, MarkLineComponent, MarkPointComponent, TitleComponent, AriaComponent } from 'echarts/components'
import { SVGRenderer } from 'echarts/renderers'
use([BarChart, LineChart, PieChart, ScatterChart, GraphChart, HeatmapChart, RadarChart, TreemapChart, SankeyChart, GaugeChart, PolarComponent, GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, VisualMapComponent, MarkLineComponent, MarkPointComponent, TitleComponent, AriaComponent, SVGRenderer])
export { init, dispose, getInstanceByDom, graphic } from 'echarts/core'
