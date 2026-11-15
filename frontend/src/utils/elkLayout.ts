import ELK from 'elkjs/lib/elk.bundled.js'
import type { Node, Edge } from '@xyflow/react'

export interface ElkLayoutOptions {
  direction?: 'DOWN' | 'RIGHT' | 'UP' | 'LEFT'
  nodeSpacing?: number
  layerSpacing?: number
  defaultNodeWidth?: number
  defaultNodeHeight?: number
}

const elk = new ELK()

/**
 * Computes deterministic hierarchical layout positions for React Flow nodes
 * and edges using the Eclipse Layout Kernel (ELK).
 */
export async function computeElkLayout(
  nodes: Node[],
  edges: Edge[],
  options: ElkLayoutOptions = {}
): Promise<{ nodes: Node[]; edges: Edge[] }> {
  if (nodes.length === 0) {
    return { nodes, edges }
  }

  const {
    direction = 'DOWN',
    nodeSpacing = 55,
    layerSpacing = 85,
    defaultNodeWidth = 190,
    defaultNodeHeight = 96,
  } = options

  const graph = {
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': direction,
      'elk.spacing.nodeNode': String(nodeSpacing),
      'elk.layered.spacing.nodeNodeBetweenLayers': String(layerSpacing),
      'elk.layered.nodePlacement.strategy': 'BRANDES_KOEPF',
      'elk.layered.cycleBreaking.strategy': 'DEPTH_FIRST',
      'elk.padding': '[top=40,left=40,bottom=40,right=40]',
    },
    children: nodes.map((node) => {
      const width = (node.width as number) || defaultNodeWidth
      const height = (node.height as number) || defaultNodeHeight
      return {
        id: node.id,
        width,
        height,
      }
    }),
    edges: edges.map((edge) => ({
      id: edge.id,
      sources: [edge.source],
      targets: [edge.target],
    })),
  }

  try {
    const layoutedGraph = await elk.layout(graph)
    const positionMap = new Map<string, { x: number; y: number }>()

    if (layoutedGraph.children) {
      for (const child of layoutedGraph.children) {
        positionMap.set(child.id, {
          x: Math.round(child.x ?? 0),
          y: Math.round(child.y ?? 0),
        })
      }
    }

    const updatedNodes = nodes.map((node) => {
      const pos = positionMap.get(node.id)
      if (!pos) return node
      return {
        ...node,
        position: pos,
      }
    })

    return { nodes: updatedNodes, edges }
  } catch (err) {
    console.warn('[computeElkLayout] Layout calculation failed, keeping positions:', err)
    return { nodes, edges }
  }
}
