"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ZoomIn,
  ZoomOut,
  RotateCcw,
  Search,
  CheckCircle2,
  XCircle,
  GitBranch,
  Layers,
  ExternalLink,
  Grid3X3,
  EyeOff,
  Tag,
  RefreshCw,
} from "lucide-react";
import {
  intelligenceApi,
  type IntelGraphEdge,
  type IntelGraphNode,
  type IntelGraphPayload,
  type IntelNodeDetail,
  type IntelRelationshipDetail,
} from "@/lib/intelligenceApi";

interface SimNode extends IntelGraphNode {
  x: number;
  y: number;
  vx: number;
  vy: number;
  pinned?: boolean;
}

interface ObsidianKnowledgeGraphProps {
  initialNodeId?: string | null;
  initialMode?: "GLOBAL" | "LOCAL";
  initialDepth?: number;
}

const NODE_TYPE_ORDER = [
  "Puta",
  "Chakra",
  "Bandha",
  "Shloka",
  "TraversalPath",
  "Concept",
  "Word",
  "Lemma",
  "Language",
  "HistoricalSource",
  "HistoricalPassage",
  "SemanticInterpretation",
  "PhoneticSequence",
  "ResearchFinding",
  "MatrixCell",
  "NumericalValue",
  "MulaVarna",
];

function distToSegment(px: number, py: number, x1: number, y1: number, x2: number, y2: number): number {
  const dx = x2 - x1;
  const dy = y2 - y1;
  const lenSq = dx * dx + dy * dy;
  if (lenSq === 0) return Math.hypot(px - x1, py - y1);
  let t = ((px - x1) * dx + (py - y1) * dy) / lenSq;
  t = Math.max(0, Math.min(1, t));
  return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
}

export function ObsidianKnowledgeGraph({
  initialNodeId = null,
  initialMode = "GLOBAL",
  initialDepth = 1,
}: ObsidianKnowledgeGraphProps) {
  const router = useRouter();

  // Graph mode & filter states
  const [mode, setMode] = useState<"GLOBAL" | "LOCAL">(initialNodeId ? "LOCAL" : initialMode);
  const [centerNodeId, setCenterNodeId] = useState<string | null>(initialNodeId);
  const [depth, setDepth] = useState<number>(initialDepth);
  const [customDepthInput, setCustomDepthInput] = useState<number>(initialDepth);
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [selectedNodeTypes, setSelectedNodeTypes] = useState<string[]>([]);
  const [selectedRelType, setSelectedRelType] = useState<string>("");
  const [selectedBandha, setSelectedBandha] = useState<string>("");
  const [selectedLanguage, setSelectedLanguage] = useState<string>("");
  const [includeSymbols, setIncludeSymbols] = useState<boolean>(false);
  const [includeCells, setIncludeCells] = useState<boolean>(false);
  const [hideUnrelated, setHideUnrelated] = useState<boolean>(false);
  const [showEdgeLabels, setShowEdgeLabels] = useState<boolean>(true);
  const [clusterGrouping, setClusterGrouping] = useState<boolean>(true);

  const [graphData, setGraphData] = useState<IntelGraphPayload | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [expandingCells, setExpandingCells] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Selection & hover inspector state
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(initialNodeId);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const [nodeDetail, setNodeDetail] = useState<IntelNodeDetail | null>(null);
  const [edgeDetail, setEdgeDetail] = useState<IntelRelationshipDetail | null>(null);
  const [verifying, setVerifying] = useState<boolean>(false);
  const [verifyNote, setVerifyNote] = useState<string>("");

  // Canvas & camera refs
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const simNodesRef = useRef<SimNode[]>([]);
  const simNodeMapRef = useRef<Map<string, SimNode>>(new Map());
  const cameraRef = useRef<{ x: number; y: number; scale: number }>({ x: 0, y: 0, scale: 1.0 });
  const dragRef = useRef<{
    type: "pan" | "node" | null;
    nodeId?: string;
    startX: number;
    startY: number;
    origCamX: number;
    origCamY: number;
    moved: boolean;
  }>({ type: null, startX: 0, startY: 0, origCamX: 0, origCamY: 0, moved: false });

  const loadGraph = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      let data: IntelGraphPayload;
      if (mode === "LOCAL" && centerNodeId) {
        data = await intelligenceApi.getLocalGraph(centerNodeId, {
          depth,
          include_cells: includeCells,
        });
      } else {
        data = await intelligenceApi.getGlobalGraph({
          node_types: selectedNodeTypes.length > 0 ? selectedNodeTypes.join(",") : undefined,
          relationship_types: selectedRelType || undefined,
          bandha_id: selectedBandha || undefined,
          language: selectedLanguage || undefined,
          search: searchQuery.trim() || undefined,
          include_cells: includeCells,
          include_symbols: includeSymbols,
        });
      }
      setGraphData(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load FalkorDB Knowledge Graph.");
    } finally {
      setLoading(false);
    }
  }, [
    mode,
    centerNodeId,
    depth,
    includeCells,
    includeSymbols,
    selectedNodeTypes,
    selectedRelType,
    selectedBandha,
    selectedLanguage,
    searchQuery,
  ]);

  useEffect(() => {
    loadGraph();
  }, [loadGraph]);

  // Load side-panel details when a node is selected
  useEffect(() => {
    if (!selectedNodeId) {
      setNodeDetail(null);
      return;
    }
    let active = true;
    intelligenceApi
      .getNodeDetails(selectedNodeId)
      .then((d) => {
        if (active) setNodeDetail(d);
      })
      .catch(() => {
        if (active) setNodeDetail(null);
      });
    return () => {
      active = false;
    };
  }, [selectedNodeId]);

  // Load edge explanation when an edge is clicked
  useEffect(() => {
    if (!selectedEdgeId) {
      setEdgeDetail(null);
      return;
    }
    let active = true;
    intelligenceApi
      .getRelationshipDetails(selectedEdgeId)
      .then((d) => {
        if (active) setEdgeDetail(d);
      })
      .catch(() => {
        if (active) setEdgeDetail(null);
      });
    return () => {
      active = false;
    };
  }, [selectedEdgeId]);

  // Compute adjacency lookup for hover highlighting & hide-unrelated filter
  const adjacency = useMemo(() => {
    const outMap = new Map<string, Set<string>>();
    const inMap = new Map<string, Set<string>>();
    if (!graphData) return { outMap, inMap };
    for (const e of graphData.edges) {
      if (!outMap.has(e.source)) outMap.set(e.source, new Set());
      outMap.get(e.source)!.add(e.target);
      if (!inMap.has(e.target)) inMap.set(e.target, new Set());
      inMap.get(e.target)!.add(e.source);
    }
    return { outMap, inMap };
  }, [graphData]);

  // Initialize deterministic cluster-seeded positions when graphData changes
  useEffect(() => {
    if (!graphData) return;
    const prevMap = simNodeMapRef.current;
    const clusters = Array.from(new Set(graphData.nodes.map((n) => n.cluster || n.node_type)));
    const clusterAngle = new Map<string, { cx: number; cy: number }>();
    clusters.forEach((cl, i) => {
      const ang = (2 * Math.PI * i) / Math.max(1, clusters.length);
      const r = clusters.length > 1 ? 190 : 0;
      clusterAngle.set(cl, { cx: Math.cos(ang) * r, cy: Math.sin(ang) * r });
    });

    const nextNodes: SimNode[] = graphData.nodes.map((n, idx) => {
      const prev = prevMap.get(n.id);
      if (prev) {
        return { ...n, x: prev.x, y: prev.y, vx: 0, vy: 0, pinned: prev.pinned };
      }
      if (n.is_center) {
        return { ...n, x: 0, y: 0, vx: 0, vy: 0 };
      }
      const cPos = clusterAngle.get(n.cluster || n.node_type) || { cx: 0, cy: 0 };
      const theta = (idx * 2.399963) % (2 * Math.PI); // golden-angle phyllotaxis
      const rad = 28 + Math.sqrt(idx + 1) * 24;
      return {
        ...n,
        x: cPos.cx + Math.cos(theta) * rad,
        y: cPos.cy + Math.sin(theta) * rad,
        vx: 0,
        vy: 0,
      };
    });

    simNodesRef.current = nextNodes;
    const nm = new Map<string, SimNode>();
    for (const sn of nextNodes) nm.set(sn.id, sn);
    simNodeMapRef.current = nm;
    cameraRef.current = { x: 0, y: 0, scale: nextNodes.length > 90 ? 0.72 : 0.95 };
  }, [graphData]);

  // Animation loop: smooth Obsidian force simulation + Retina Canvas rendering
  useEffect(() => {
    const canvas = canvasRef.current;
    const container = containerRef.current;
    if (!canvas || !container || !graphData) return;

    let animId = 0;
    let tick = 0;
    const edges = graphData.edges;

    const render = () => {
      const rect = container.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      const width = Math.max(320, Math.floor(rect.width));
      const height = Math.max(420, Math.floor(rect.height));
      if (canvas.width !== Math.floor(width * dpr) || canvas.height !== Math.floor(height * dpr)) {
        canvas.width = Math.floor(width * dpr);
        canvas.height = Math.floor(height * dpr);
      }

      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      const nodes = simNodesRef.current;
      const nodeMap = simNodeMapRef.current;

      // Physics step (cool down smoothly after 180 ticks for zero CPU waste while keeping dragging live)
      const alpha = tick < 200 ? Math.max(0.02, 0.35 * (1 - tick / 200)) : 0.0;
      if (alpha > 0 && nodes.length > 1) {
        const nCount = nodes.length;
        // Cluster centroids
        const clusterCenters = new Map<string, { x: number; y: number; n: number }>();
        if (clusterGrouping) {
          for (const nd of nodes) {
            const k = nd.cluster || nd.node_type;
            const c = clusterCenters.get(k);
            if (c) {
              c.x += nd.x;
              c.y += nd.y;
              c.n += 1;
            } else {
              clusterCenters.set(k, { x: nd.x, y: nd.y, n: 1 });
            }
          }
        }

        // Repulsion (spatial stride cap for large graphs)
        const repStrength = nCount > 250 ? 900 : 1800;
        for (let i = 0; i < nCount; i++) {
          const a = nodes[i];
          if (a.pinned || a.is_center) continue;
          // Gentle gravity toward origin + cluster cohesion
          a.vx += -a.x * 0.008 * alpha;
          a.vy += -a.y * 0.008 * alpha;
          if (clusterGrouping) {
            const cc = clusterCenters.get(a.cluster || a.node_type);
            if (cc && cc.n > 1) {
              a.vx += (cc.x / cc.n - a.x) * 0.015 * alpha;
              a.vy += (cc.y / cc.n - a.y) * 0.015 * alpha;
            }
          }
          const step = nCount > 350 ? 2 : 1;
          for (let j = i + 1; j < nCount; j += step) {
            const b = nodes[j];
            let dx = a.x - b.x;
            let dy = a.y - b.y;
            let d2 = dx * dx + dy * dy;
            if (d2 < 1) {
              dx = 0.5;
              dy = 0.5;
              d2 = 0.5;
            }
            if (d2 > 90000) continue;
            const f = (repStrength * alpha) / d2;
            const invD = 1 / Math.sqrt(d2);
            const fx = dx * invD * f;
            const fy = dy * invD * f;
            a.vx += fx;
            a.vy += fy;
            if (!b.pinned && !b.is_center) {
              b.vx -= fx;
              b.vy -= fy;
            }
          }
        }

        // Spring attraction along edges
        for (const e of edges) {
          const a = nodeMap.get(e.source);
          const b = nodeMap.get(e.target);
          if (!a || !b) continue;
          const dx = b.x - a.x;
          const dy = b.y - a.y;
          const dist = Math.max(1, Math.hypot(dx, dy));
          const targetLen = e.edge_category === "VERIFIED" ? 85 : 130;
          const k = (dist - targetLen) * 0.025 * alpha;
          const fx = (dx / dist) * k;
          const fy = (dy / dist) * k;
          if (!a.pinned && !a.is_center) {
            a.vx += fx;
            a.vy += fy;
          }
          if (!b.pinned && !b.is_center) {
            b.vx -= fx;
            b.vy -= fy;
          }
        }

        // Integrate velocities with damping
        for (const nd of nodes) {
          if (nd.pinned || nd.is_center) continue;
          nd.vx *= 0.82;
          nd.vy *= 0.82;
          nd.x += Math.max(-24, Math.min(24, nd.vx));
          nd.y += Math.max(-24, Math.min(24, nd.vy));
        }
        tick += 1;
      }

      // Draw Obsidian dark background + subtle dot grid
      ctx.save();
      ctx.scale(dpr, dpr);
      ctx.fillStyle = "#14151C";
      ctx.fillRect(0, 0, width, height);

      const cam = cameraRef.current;
      ctx.translate(width / 2 + cam.x, height / 2 + cam.y);
      ctx.scale(cam.scale, cam.scale);

      const activeFocusId = hoveredNodeId || selectedNodeId;
      const outNeighbors = activeFocusId ? adjacency.outMap.get(activeFocusId) || new Set<string>() : new Set<string>();
      const inNeighbors = activeFocusId ? adjacency.inMap.get(activeFocusId) || new Set<string>() : new Set<string>();

      // Draw edges
      for (const e of edges) {
        const a = nodeMap.get(e.source);
        const b = nodeMap.get(e.target);
        if (!a || !b) continue;

        const isOutOfFocus = activeFocusId === e.source;
        const isInOfFocus = activeFocusId === e.target;
        const isConnected = isOutOfFocus || isInOfFocus;
        const isSelectedEdge = selectedEdgeId === e.edge_id;

        if (hideUnrelated && activeFocusId && !isConnected && !isSelectedEdge) continue;

        ctx.save();
        ctx.beginPath();
        ctx.setLineDash(e.style?.dash || []);
        let strokeColor = e.style?.color || "#64748B";
        let lineW = e.style?.width || 1.4;
        let alphaEdge = activeFocusId ? (isConnected ? 0.95 : 0.14) : 0.52;

        if (isOutOfFocus) {
          strokeColor = "#FB923C"; // Outgoing highlight (warm orange)
          lineW = 2.4;
        } else if (isInOfFocus) {
          strokeColor = "#38BDF8"; // Incoming highlight (sky cyan)
          lineW = 2.4;
        }
        if (isSelectedEdge) {
          strokeColor = "#FACC15";
          lineW = 3.2;
          alphaEdge = 1.0;
        }

        ctx.strokeStyle = strokeColor;
        ctx.globalAlpha = alphaEdge;
        ctx.lineWidth = lineW / Math.max(0.6, Math.sqrt(cam.scale));
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(b.x, b.y);
        ctx.stroke();
        ctx.setLineDash([]);

        // Directional arrowhead near target node
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const dist = Math.hypot(dx, dy);
        if (dist > 16) {
          const ux = dx / dist;
          const uy = dy / dist;
          const tipX = b.x - ux * (b.radius + 4);
          const tipY = b.y - uy * (b.radius + 4);
          const ah = 6;
          ctx.beginPath();
          ctx.fillStyle = strokeColor;
          ctx.moveTo(tipX, tipY);
          ctx.lineTo(tipX - ux * ah - uy * (ah * 0.55), tipY - uy * ah + ux * (ah * 0.55));
          ctx.lineTo(tipX - ux * ah + uy * (ah * 0.55), tipY - uy * ah - ux * (ah * 0.55));
          ctx.closePath();
          ctx.fill();
        }

        // Edge label on hover/selection or zoomed-in local graph
        if (showEdgeLabels && (isConnected || isSelectedEdge || (mode === "LOCAL" && cam.scale >= 0.85))) {
          const mx = (a.x + b.x) / 2;
          const my = (a.y + b.y) / 2;
          ctx.globalAlpha = isConnected || isSelectedEdge ? 0.96 : 0.6;
          ctx.font = "500 8.5px ui-monospace, SFMono-Regular, monospace";
          ctx.fillStyle = isSelectedEdge ? "#FEF08A" : "#CBD5E1";
          ctx.textAlign = "center";
          ctx.fillText(e.relationship_type, mx, my - 3);
        }
        ctx.restore();
      }

      // Draw nodes
      for (const nd of nodes) {
        const isFocus = activeFocusId === nd.id;
        const isAdjOut = outNeighbors.has(nd.id);
        const isAdjIn = inNeighbors.has(nd.id);
        const isNeighbor = isAdjOut || isAdjIn;
        const isSel = selectedNodeId === nd.id;

        if (hideUnrelated && activeFocusId && !isFocus && !isNeighbor) continue;

        const dimmed = Boolean(activeFocusId && !isFocus && !isNeighbor);
        const r = nd.radius + Math.min(6, Math.sqrt(nd.degree || 0) * 1.1);

        ctx.save();
        ctx.globalAlpha = dimmed ? 0.2 : 1.0;

        // Subtle Obsidian glow on focused/center/selected node
        if (isFocus || isSel || nd.is_center) {
          ctx.beginPath();
          ctx.arc(nd.x, nd.y, r + 7, 0, Math.PI * 2);
          ctx.fillStyle = isSel ? "rgba(250, 204, 21, 0.22)" : "rgba(99, 102, 241, 0.25)";
          ctx.fill();
        }

        ctx.beginPath();
        ctx.arc(nd.x, nd.y, r, 0, Math.PI * 2);
        ctx.fillStyle = nd.color;
        ctx.fill();

        ctx.lineWidth = isSel ? 2.8 : isFocus || isNeighbor ? 2.0 : 1.0;
        ctx.strokeStyle = isSel
          ? "#FACC15"
          : isAdjOut
            ? "#FB923C"
            : isAdjIn
              ? "#38BDF8"
              : "#0B0C10";
        ctx.stroke();

        // Crisp readable label (progressively revealed by degree or zoom so large graphs stay uncluttered)
        const showLabel =
          isFocus ||
          isSel ||
          isNeighbor ||
          nd.is_center ||
          nd.node_type === "Puta" ||
          nd.node_type === "Chakra" ||
          nd.node_type === "Shloka" ||
          nd.node_type === "Bandha" ||
          cam.scale >= 1.05 ||
          nodes.length <= 45;

        if (showLabel) {
          const shortName = nd.name.length > 30 ? nd.name.slice(0, 28) + "…" : nd.name;
          ctx.font = `${isFocus || isSel ? "600" : "500"} ${Math.max(9.5, 11 / Math.max(0.85, Math.sqrt(cam.scale)))}px "Noto Sans Kannada", Inter, system-ui, sans-serif`;
          ctx.textAlign = "center";
          ctx.fillStyle = isSel ? "#FEF08A" : "#E2E8F0";
          ctx.fillText(shortName, nd.x, nd.y + r + 13);
        }
        ctx.restore();
      }

      ctx.restore();
      animId = requestAnimationFrame(render);
    };

    animId = requestAnimationFrame(render);
    return () => cancelAnimationFrame(animId);
  }, [graphData, hoveredNodeId, selectedNodeId, selectedEdgeId, adjacency, hideUnrelated, showEdgeLabels, clusterGrouping, mode]);

  const screenToWorld = (clientX: number, clientY: number) => {
    const canvas = canvasRef.current;
    if (!canvas) return { x: 0, y: 0 };
    const rect = canvas.getBoundingClientRect();
    const sx = clientX - rect.left;
    const sy = clientY - rect.top;
    const cam = cameraRef.current;
    return {
      x: (sx - rect.width / 2 - cam.x) / cam.scale,
      y: (sy - rect.height / 2 - cam.y) / cam.scale,
    };
  };

  const hitTestNode = (wx: number, wy: number): SimNode | null => {
    const nodes = simNodesRef.current;
    for (let i = nodes.length - 1; i >= 0; i--) {
      const nd = nodes[i];
      const r = nd.radius + Math.min(6, Math.sqrt(nd.degree || 0) * 1.1) + 4;
      if (Math.hypot(wx - nd.x, wy - nd.y) <= r) return nd;
    }
    return null;
  };

  const hitTestEdge = (wx: number, wy: number): IntelGraphEdge | null => {
    if (!graphData) return null;
    const nm = simNodeMapRef.current;
    let best: IntelGraphEdge | null = null;
    let bestDist = 7 / Math.max(0.5, cameraRef.current.scale);
    for (const e of graphData.edges) {
      const a = nm.get(e.source);
      const b = nm.get(e.target);
      if (!a || !b) continue;
      const d = distToSegment(wx, wy, a.x, a.y, b.x, b.y);
      if (d < bestDist) {
        bestDist = d;
        best = e;
      }
    }
    return best;
  };

  const handlePointerDown = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const { x, y } = screenToWorld(e.clientX, e.clientY);
    const hitN = hitTestNode(x, y);
    if (hitN) {
      dragRef.current = {
        type: "node",
        nodeId: hitN.id,
        startX: e.clientX,
        startY: e.clientY,
        origCamX: hitN.x,
        origCamY: hitN.y,
        moved: false,
      };
      hitN.pinned = true;
    } else {
      dragRef.current = {
        type: "pan",
        startX: e.clientX,
        startY: e.clientY,
        origCamX: cameraRef.current.x,
        origCamY: cameraRef.current.y,
        moved: false,
      };
    }
  };

  const handlePointerMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const d = dragRef.current;
    if (d.type === "node" && d.nodeId) {
      const nd = simNodeMapRef.current.get(d.nodeId);
      if (nd) {
        const dx = (e.clientX - d.startX) / cameraRef.current.scale;
        const dy = (e.clientY - d.startY) / cameraRef.current.scale;
        if (Math.hypot(dx, dy) > 3) d.moved = true;
        nd.x = d.origCamX + dx;
        nd.y = d.origCamY + dy;
      }
      return;
    }
    if (d.type === "pan") {
      const dx = e.clientX - d.startX;
      const dy = e.clientY - d.startY;
      if (Math.hypot(dx, dy) > 3) d.moved = true;
      cameraRef.current.x = d.origCamX + dx;
      cameraRef.current.y = d.origCamY + dy;
      return;
    }
    const { x, y } = screenToWorld(e.clientX, e.clientY);
    const hitN = hitTestNode(x, y);
    setHoveredNodeId(hitN ? hitN.id : null);
  };

  const handlePointerUp = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const d = dragRef.current;
    if (!d.moved) {
      const { x, y } = screenToWorld(e.clientX, e.clientY);
      const hitN = hitTestNode(x, y);
      if (hitN) {
        setSelectedNodeId(hitN.id);
        setSelectedEdgeId(null);
      } else {
        const hitE = hitTestEdge(x, y);
        if (hitE) {
          setSelectedEdgeId(hitE.edge_id);
          setSelectedNodeId(null);
        }
      }
    }
    dragRef.current.type = null;
  };

  const handleDoubleClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const { x, y } = screenToWorld(e.clientX, e.clientY);
    const hitN = hitTestNode(x, y);
    if (!hitN) return;
    // Double-click navigates to source record for Shloka/Chakra or opens Local Graph for concepts/words
    if (hitN.node_type === "Shloka") {
      const lbl = String(hitN.metadata?.label || "").replace("Shloka ", "");
      const cpId = lbl === "Title / Colophon" ? "shloka_Title" : `shloka_${lbl}`;
      router.push(`/?colourPath=${encodeURIComponent(cpId)}`);
      return;
    }
    if (hitN.node_type === "Chakra") {
      router.push("/");
      return;
    }
    setCenterNodeId(hitN.id);
    setMode("LOCAL");
    setSelectedNodeId(hitN.id);
  };

  const handleWheel = (e: React.WheelEvent<HTMLCanvasElement>) => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.12 : 0.89;
    cameraRef.current.scale = Math.max(0.25, Math.min(3.5, cameraRef.current.scale * factor));
  };

  const openLocalForNode = (nid: string) => {
    setCenterNodeId(nid);
    setMode("LOCAL");
    setSelectedNodeId(nid);
    setSelectedEdgeId(null);
  };

  const handleExpandCells = async (nid: string) => {
    setExpandingCells(true);
    try {
      const res = await intelligenceApi.expandCells(nid, 36);
      setIncludeCells(true);
      setCenterNodeId(nid);
      setMode("LOCAL");
      setGraphData(res.local_graph);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to expand matrix cells.");
    } finally {
      setExpandingCells(false);
    }
  };

  const handleVerifyEdgeDiscovery = async (decision: "ACCEPTED" | "REJECTED") => {
    const discId = edgeDetail?.relationship?.discovery_id;
    if (!discId) return;
    setVerifying(true);
    try {
      await intelligenceApi.verifyDiscovery(discId, {
        decision,
        reviewer_id: "researcher",
        note: verifyNote.trim() || undefined,
      });
      setVerifyNote("");
      await loadGraph();
      if (selectedEdgeId) {
        const refreshed = await intelligenceApi.getRelationshipDetails(selectedEdgeId);
        setEdgeDetail(refreshed);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to verify relationship.");
    } finally {
      setVerifying(false);
    }
  };

  const toggleNodeType = (nt: string) => {
    setSelectedNodeTypes((prev) =>
      prev.includes(nt) ? prev.filter((x) => x !== nt) : [...prev, nt]
    );
  };

  return (
    <div className="w-full min-w-0 space-y-3">
      {/* Top Graph Toolbar */}
      <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-3.5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          {/* Global vs Local Mode + Depth Selector */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] p-0.5 text-[12px]">
              <button
                type="button"
                onClick={() => {
                  setMode("GLOBAL");
                  setIncludeCells(false);
                }}
                className={`px-3 py-1 rounded-[4px] font-medium transition-colors cursor-pointer ${
                  mode === "GLOBAL"
                    ? "bg-[var(--brand-primary)] text-white"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                Global Graph
              </button>
              <button
                type="button"
                disabled={!centerNodeId && !selectedNodeId}
                onClick={() => {
                  const target = centerNodeId || selectedNodeId;
                  if (target) {
                    setCenterNodeId(target);
                    setMode("LOCAL");
                  }
                }}
                className={`px-3 py-1 rounded-[4px] font-medium transition-colors cursor-pointer disabled:opacity-40 ${
                  mode === "LOCAL"
                    ? "bg-[var(--brand-primary)] text-white"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                Local Graph
              </button>
            </div>

            {mode === "LOCAL" && (
              <div className="flex items-center gap-1.5 text-[12px]">
                <span className="text-[var(--text-secondary)] font-medium">Depth:</span>
                {[1, 2, 3].map((d) => (
                  <button
                    key={d}
                    type="button"
                    onClick={() => {
                      setDepth(d);
                      setCustomDepthInput(d);
                    }}
                    className={`px-2 py-0.5 rounded border font-mono-tech text-[11px] cursor-pointer ${
                      depth === d
                        ? "bg-[var(--brand-primary)] text-white border-[var(--brand-primary)]"
                        : "bg-white border-[var(--border-neutral)]"
                    }`}
                  >
                    {d}
                  </button>
                ))}
                <input
                  type="number"
                  min={1}
                  max={4}
                  value={customDepthInput}
                  onChange={(e) => {
                    const v = Math.max(1, Math.min(4, Number(e.target.value) || 1));
                    setCustomDepthInput(v);
                    setDepth(v);
                  }}
                  title="Custom graph traversal depth (1–4)"
                  className="w-12 h-6 px-1.5 rounded border border-[var(--border-neutral)] font-mono-tech text-[11px]"
                />
              </div>
            )}
          </div>

          {/* Search & Quick Filters */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--text-secondary)]" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search ślokas, words, concepts..."
                className="h-8 pl-8 pr-3 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[12px] w-56"
              />
            </div>

            <select
              value={selectedBandha}
              onChange={(e) => setSelectedBandha(e.target.value)}
              className="h-8 px-2 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[12px]"
            >
              <option value="">All Bandhas</option>
              <option value="CHAKRA_BANDHA">Chakra Bandha</option>
              <option value="SHRENI_BANDHA">Shreni Bandha</option>
              <option value="NAVAMANKA_BANDHA">Navamanka Bandha</option>
            </select>

            <select
              value={selectedLanguage}
              onChange={(e) => setSelectedLanguage(e.target.value)}
              className="h-8 px-2 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[12px]"
            >
              <option value="">All Languages</option>
              <option value="Old Kannada">Old Kannada</option>
              <option value="Sanskrit">Sanskrit</option>
              <option value="Prakrit">Jain Prakrit</option>
            </select>

            <select
              value={selectedRelType}
              onChange={(e) => setSelectedRelType(e.target.value)}
              className="h-8 px-2 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[12px]"
            >
              <option value="">All Relationships</option>
              <option value="SHARES_WORD_WITH">SHARES_WORD_WITH</option>
              <option value="SHARES_PATTERN_WITH">SHARES_PATTERN_WITH</option>
              <option value="SEMANTICALLY_RELATED_TO">SEMANTICALLY_RELATED_TO</option>
              <option value="PHONETICALLY_SIMILAR_TO">PHONETICALLY_SIMILAR_TO</option>
              <option value="EXPRESSES_CONCEPT">EXPRESSES_CONCEPT</option>
              <option value="CONTAINS_WORD">CONTAINS_WORD</option>
              <option value="HAS_LEMMA">HAS_LEMMA</option>
              <option value="SUPPORTED_BY">SUPPORTED_BY</option>
              <option value="FORMS_SHLOKA">FORMS_SHLOKA</option>
            </select>

            <button
              type="button"
              onClick={() => loadGraph()}
              className="h-8 px-2.5 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-secondary)] text-[12px] inline-flex items-center gap-1 cursor-pointer"
              title="Refresh from FalkorDB"
            >
              <RefreshCw className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        {/* Node Type Filter Chips & View Switches */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--border-neutral)] text-[11px]">
          <div className="flex flex-wrap items-center gap-1.5">
            {NODE_TYPE_ORDER.filter((nt) => graphData?.legend?.nodes?.[nt]).map((nt) => {
              const vis = graphData!.legend.nodes[nt];
              const count = graphData?.graph_totals?.nodes_by_type?.[nt] ?? 0;
              if (count === 0 && nt === "MatrixCell") return null;
              const isAct = selectedNodeTypes.includes(nt);
              return (
                <button
                  key={nt}
                  type="button"
                  onClick={() => toggleNodeType(nt)}
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border transition-all cursor-pointer ${
                    isAct
                      ? "bg-[#1E293B] text-white border-[#334155] font-semibold"
                      : "bg-[var(--bg-surface-secondary)] text-[var(--text-primary)] border-[var(--border-neutral)] hover:border-[var(--brand-primary)]"
                  }`}
                >
                  <span
                    className="w-2 h-2 rounded-full shrink-0"
                    style={{ backgroundColor: vis.color }}
                  />
                  <span>{nt}</span>
                  {count > 0 && <span className="opacity-65 font-mono-tech">({count})</span>}
                </button>
              );
            })}
            {selectedNodeTypes.length > 0 && (
              <button
                type="button"
                onClick={() => setSelectedNodeTypes([])}
                className="underline text-[var(--brand-primary)] ml-1 cursor-pointer"
              >
                Clear types
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-3 text-[var(--text-secondary)]">
            <label className="inline-flex items-center gap-1 cursor-pointer">
              <input
                type="checkbox"
                checked={hideUnrelated}
                onChange={(e) => setHideUnrelated(e.target.checked)}
                className="accent-[var(--brand-primary)]"
              />
              <EyeOff className="w-3 h-3" /> Hide unrelated
            </label>
            <label className="inline-flex items-center gap-1 cursor-pointer">
              <input
                type="checkbox"
                checked={showEdgeLabels}
                onChange={(e) => setShowEdgeLabels(e.target.checked)}
                className="accent-[var(--brand-primary)]"
              />
              <Tag className="w-3 h-3" /> Edge labels
            </label>
            <label className="inline-flex items-center gap-1 cursor-pointer">
              <input
                type="checkbox"
                checked={clusterGrouping}
                onChange={(e) => setClusterGrouping(e.target.checked)}
                className="accent-[var(--brand-primary)]"
              />
              <Layers className="w-3 h-3" /> Cluster groups
            </label>
            <label className="inline-flex items-center gap-1 cursor-pointer">
              <input
                type="checkbox"
                checked={includeSymbols}
                onChange={(e) => setIncludeSymbols(e.target.checked)}
                className="accent-[var(--brand-primary)]"
              />
              64 Mūla Varṇas
            </label>
          </div>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-[8px] bg-red-50 border border-red-200 text-red-900 text-[12px]">
          {error}
        </div>
      )}

      {/* Main Split Workspace: Obsidian Canvas (Left) + Side Inspector Panel (Right) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        {/* Obsidian Graph Canvas */}
        <div className="lg:col-span-8 xl:col-span-9 rounded-[10px] border border-[#2A2D3E] bg-[#14151C] overflow-hidden flex flex-col min-h-[640px]">
          {/* Canvas Header Bar */}
          <div className="px-3.5 py-2 border-b border-[#262938] bg-[#1B1D27] text-[#CBD5E1] flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono-tech">
            <div className="flex flex-wrap items-center gap-3">
              <span className="font-semibold text-white">
                {mode === "LOCAL" ? `LOCAL GRAPH · depth ${depth}` : "GLOBAL FALKORDB KNOWLEDGE GRAPH"}
              </span>
              {graphData && (
                <span>
                  Showing <strong>{graphData.returned_counts.nodes}</strong> nodes ·{" "}
                  <strong>{graphData.returned_counts.edges}</strong> edges
                </span>
              )}
              <span className="hidden md:inline text-[#94A3B8]">
                Click node/edge to inspect · Double-click to open record · Scroll to zoom · Drag to pan
              </span>
            </div>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => (cameraRef.current.scale = Math.min(3.5, cameraRef.current.scale * 1.2))}
                className="p-1 rounded bg-[#262938] hover:bg-[#33374B] text-white cursor-pointer"
                title="Zoom in"
              >
                <ZoomIn className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => (cameraRef.current.scale = Math.max(0.25, cameraRef.current.scale * 0.82))}
                className="p-1 rounded bg-[#262938] hover:bg-[#33374B] text-white cursor-pointer"
                title="Zoom out"
              >
                <ZoomOut className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => (cameraRef.current = { x: 0, y: 0, scale: 0.9 })}
                className="p-1 rounded bg-[#262938] hover:bg-[#33374B] text-white cursor-pointer"
                title="Reset view"
              >
                <RotateCcw className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          <div ref={containerRef} className="relative flex-1 min-h-[540px]">
            {loading && (
              <div className="absolute inset-0 z-20 flex items-center justify-center bg-[#14151C]/75 text-[#E2E8F0] text-[13px] font-mono-tech">
                Loading live FalkorDB graph...
              </div>
            )}
            <canvas
              ref={canvasRef}
              onMouseDown={handlePointerDown}
              onMouseMove={handlePointerMove}
              onMouseUp={handlePointerUp}
              onMouseLeave={() => {
                dragRef.current.type = null;
                setHoveredNodeId(null);
              }}
              onDoubleClick={handleDoubleClick}
              onWheel={handleWheel}
              className="w-full h-full block cursor-grab active:cursor-grabbing"
            />
          </div>

          {/* Edge Authority & Direction Legend */}
          <div className="px-3.5 py-2 border-t border-[#262938] bg-[#1B1D27] text-[#CBD5E1] flex flex-wrap items-center justify-between gap-2 text-[10.5px]">
            <div className="flex flex-wrap items-center gap-3">
              <span className="inline-flex items-center gap-1.5">
                <span className="inline-block w-5 h-0.5 bg-[#64748B]" /> Verified structural
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="inline-block w-5 border-t-2 border-dashed border-[#0EA5E9]" /> Historical evidence
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="inline-block w-5 border-t-2 border-dashed border-[#10B981]" /> Accepted similarity
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="inline-block w-5 border-t-2 border-dotted border-[#F59E0B]" /> Candidate discovery
              </span>
            </div>
            <div className="flex items-center gap-3">
              <span className="inline-flex items-center gap-1">
                <span className="w-2.5 h-2.5 rounded-full bg-[#FB923C]" /> Outgoing
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-2.5 h-2.5 rounded-full bg-[#38BDF8]" /> Incoming
              </span>
            </div>
          </div>
        </div>

        {/* Right Side Panel: Selected Node Details OR Relationship Explanation */}
        <aside className="lg:col-span-4 xl:col-span-3 rounded-[10px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] p-4 flex flex-col gap-3 max-h-[680px] overflow-y-auto">
          {nodeDetail ? (
            <>
              <div className="space-y-1.5 border-b border-[var(--border-neutral)] pb-3">
                <div className="flex items-center justify-between gap-2">
                  <span
                    className="px-2 py-0.5 rounded-full text-[10px] font-mono-tech font-semibold text-white"
                    style={{ backgroundColor: nodeDetail.node.color }}
                  >
                    {nodeDetail.node.node_type}
                  </span>
                  <span className="text-[10px] font-mono-tech text-[var(--text-secondary)]">
                    {nodeDetail.node.verification_status}
                  </span>
                </div>
                <h2 className="text-[15px] font-semibold font-kannada break-words" lang="kn">
                  {nodeDetail.node.name}
                </h2>
                <div className="text-[10px] font-mono-tech text-[var(--text-secondary)] break-all">
                  ID: {nodeDetail.node.id}
                </div>

                {/* Node Action Buttons */}
                <div className="flex flex-wrap gap-1.5 pt-1">
                  <button
                    type="button"
                    onClick={() => openLocalForNode(nodeDetail.node.id)}
                    className="px-2.5 py-1 rounded bg-[var(--brand-primary)] text-white text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer"
                  >
                    <GitBranch className="w-3 h-3" /> Local Graph
                  </button>
                  {(nodeDetail.node.node_type === "Shloka" ||
                    nodeDetail.node.node_type === "Chakra" ||
                    nodeDetail.node.node_type === "TraversalPath") && (
                    <button
                      type="button"
                      disabled={expandingCells}
                      onClick={() => handleExpandCells(nodeDetail.node.id)}
                      className="px-2.5 py-1 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer disabled:opacity-50"
                    >
                      <Grid3X3 className="w-3 h-3" /> {expandingCells ? "Expanding..." : "Expand Cells"}
                    </button>
                  )}
                  {nodeDetail.node.node_type === "Shloka" && (
                    <button
                      type="button"
                      onClick={() => {
                        const lbl = String(nodeDetail.node.metadata?.label || "").replace("Shloka ", "");
                        const cpId = lbl === "Title / Colophon" ? "shloka_Title" : `shloka_${lbl}`;
                        router.push(`/?colourPath=${encodeURIComponent(cpId)}`);
                      }}
                      className="px-2.5 py-1 rounded border border-emerald-300 bg-emerald-50 text-emerald-900 text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer"
                    >
                      <ExternalLink className="w-3 h-3" /> Decode in Chakra
                    </button>
                  )}
                </div>
              </div>

              {/* Shloka-specific Scholarly Readout */}
              {nodeDetail.node.node_type === "Shloka" && (
                <div className="space-y-2.5 text-[12px]">
                  {Boolean(nodeDetail.node.metadata?.decoded_kannada) && (
                    <div className="p-2.5 rounded bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] space-y-1">
                      <div className="text-[10px] font-semibold uppercase text-[var(--text-secondary)]">
                        Decoded Kannada (NFC)
                      </div>
                      <div className="font-kannada text-[15px] leading-relaxed break-words" lang="kn">
                        {String(nodeDetail.node.metadata.decoded_kannada)}
                      </div>
                    </div>
                  )}
                  {Boolean(nodeDetail.node.metadata?.english_meaning) && (
                    <div className="space-y-0.5">
                      <div className="text-[10px] font-semibold uppercase text-[var(--text-secondary)]">
                        English Semantic Meaning
                      </div>
                      <div className="leading-relaxed">{String(nodeDetail.node.metadata.english_meaning)}</div>
                    </div>
                  )}
                  {Array.isArray(nodeDetail.node.metadata?.numeric_sequence) && (
                    <div className="space-y-0.5">
                      <div className="text-[10px] font-semibold uppercase text-[var(--text-secondary)]">
                        Numerical Sequence ({(nodeDetail.node.metadata.numeric_sequence as number[]).length} symbols)
                      </div>
                      <div className="font-mono-tech text-[10.5px] p-2 rounded bg-[var(--bg-surface-secondary)] max-h-20 overflow-y-auto break-words">
                        {(nodeDetail.node.metadata.numeric_sequence as number[]).join(", ")}
                      </div>
                    </div>
                  )}
                  {Boolean(nodeDetail.node.metadata?.phonetic_sequence) && (
                    <div className="space-y-0.5">
                      <div className="text-[10px] font-semibold uppercase text-[var(--text-secondary)]">
                        Normalized Phonetics (64 Mūla Varṇas)
                      </div>
                      <div className="font-mono-tech text-[10.5px] p-2 rounded bg-[var(--bg-surface-secondary)] max-h-16 overflow-y-auto break-words">
                        {String(nodeDetail.node.metadata.phonetic_sequence)}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* Generic Metadata Key/Value Readout for non-Shloka nodes */}
              {nodeDetail.node.node_type !== "Shloka" &&
                Object.keys(nodeDetail.node.metadata || {}).length > 0 && (
                  <div className="space-y-1.5 text-[11.5px] p-2.5 rounded bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
                    {Object.entries(nodeDetail.node.metadata)
                      .filter(([, v]) => v !== null && v !== undefined && v !== "")
                      .slice(0, 8)
                      .map(([k, v]) => (
                        <div key={k} className="break-words">
                          <strong className="font-mono-tech text-[10px] uppercase text-[var(--text-secondary)]">
                            {k}:
                          </strong>{" "}
                          <span className="font-kannada" lang="kn">
                            {typeof v === "object" ? JSON.stringify(v) : String(v)}
                          </span>
                        </div>
                      ))}
                  </div>
                )}

              {/* Connected Outgoing & Incoming Relationships */}
              <div className="space-y-2 text-[11.5px]">
                <div className="font-semibold text-[var(--text-secondary)] uppercase text-[10.5px]">
                  Connected Relationships ({nodeDetail.total_connections})
                </div>
                <div className="space-y-1 max-h-[260px] overflow-y-auto">
                  {nodeDetail.outgoing_relationships.map((rel) => (
                    <div
                      key={rel.edge_id}
                      className="p-2 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)]/60 flex flex-col gap-0.5"
                    >
                      <div className="flex items-center justify-between gap-1">
                        <button
                          type="button"
                          onClick={() => {
                            setSelectedEdgeId(rel.edge_id);
                            setSelectedNodeId(null);
                          }}
                          className="text-[10px] font-mono-tech font-semibold text-orange-700 hover:underline cursor-pointer"
                        >
                          → {rel.relationship_type}
                        </button>
                        <span className="text-[9.5px] font-mono-tech text-[var(--text-secondary)]">
                          {rel.score.toFixed(2)}
                        </span>
                      </div>
                      <button
                        type="button"
                        onClick={() => rel.neighbor_id && setSelectedNodeId(rel.neighbor_id)}
                        className="text-left font-kannada text-[12px] hover:underline cursor-pointer truncate"
                        lang="kn"
                      >
                        {rel.neighbor_name} <span className="text-[10px] text-[var(--text-secondary)]">({rel.neighbor_type})</span>
                      </button>
                    </div>
                  ))}
                  {nodeDetail.incoming_relationships.map((rel) => (
                    <div
                      key={rel.edge_id}
                      className="p-2 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)]/60 flex flex-col gap-0.5"
                    >
                      <div className="flex items-center justify-between gap-1">
                        <button
                          type="button"
                          onClick={() => {
                            setSelectedEdgeId(rel.edge_id);
                            setSelectedNodeId(null);
                          }}
                          className="text-[10px] font-mono-tech font-semibold text-sky-700 hover:underline cursor-pointer"
                        >
                          ← {rel.relationship_type}
                        </button>
                        <span className="text-[9.5px] font-mono-tech text-[var(--text-secondary)]">
                          {rel.score.toFixed(2)}
                        </span>
                      </div>
                      <button
                        type="button"
                        onClick={() => rel.neighbor_id && setSelectedNodeId(rel.neighbor_id)}
                        className="text-left font-kannada text-[12px] hover:underline cursor-pointer truncate"
                        lang="kn"
                      >
                        {rel.neighbor_name} <span className="text-[10px] text-[var(--text-secondary)]">({rel.neighbor_type})</span>
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            </>
          ) : edgeDetail ? (
            <div className="space-y-3 text-[12px]">
              <div className="border-b border-[var(--border-neutral)] pb-2.5 space-y-1">
                <div className="text-[10px] font-mono-tech uppercase text-[var(--text-secondary)]">
                  Relationship Provenance &amp; Explanation
                </div>
                <div className="text-[14px] font-mono-tech font-semibold text-[var(--brand-primary)]">
                  {edgeDetail.relationship.relationship_type}
                </div>
                <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedNodeId(edgeDetail.source_node.id);
                      setSelectedEdgeId(null);
                    }}
                    className="underline font-medium cursor-pointer"
                  >
                    {edgeDetail.source_node.name}
                  </button>
                  <span>→</span>
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedNodeId(edgeDetail.target_node.id);
                      setSelectedEdgeId(null);
                    }}
                    className="underline font-medium cursor-pointer"
                  >
                    {edgeDetail.target_node.name}
                  </button>
                </div>
              </div>

              <div className="p-2.5 rounded bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] leading-relaxed">
                {edgeDetail.relationship.explanation}
              </div>

              {/* Separated Similarity Dimensions */}
              {Object.keys(edgeDetail.relationship.dimensions || {}).length > 0 && (
                <div className="space-y-1.5">
                  <div className="text-[10.5px] font-semibold uppercase text-[var(--text-secondary)]">
                    Independent Similarity Dimensions
                  </div>
                  {Object.entries(edgeDetail.relationship.dimensions).map(([dim, val]) => (
                    <div key={dim} className="space-y-0.5">
                      <div className="flex justify-between text-[11px] font-mono-tech">
                        <span>{dim}</span>
                        <span>{(Number(val) * 100).toFixed(1)}%</span>
                      </div>
                      <div className="h-1.5 rounded bg-[var(--bg-surface-secondary)] overflow-hidden">
                        <div
                          className="h-full bg-[var(--brand-primary)]"
                          style={{ width: `${Math.min(100, Math.round(Number(val) * 100))}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              )}

              <div className="text-[10.5px] font-mono-tech text-[var(--text-secondary)] space-y-0.5">
                <div>Status: <strong>{edgeDetail.relationship.verification_status}</strong> ({edgeDetail.relationship.edge_category})</div>
                <div>Method: {edgeDetail.relationship.discovery_method}</div>
                <div>Algorithm: {edgeDetail.relationship.algorithm_version}</div>
                {edgeDetail.relationship.source_ids.length > 0 && (
                  <div className="break-all">Evidence IDs: {edgeDetail.relationship.source_ids.join(", ")}</div>
                )}
              </div>

              {/* Researcher Accept / Reject Decision Controls */}
              {edgeDetail.relationship.discovery_id && (
                <div className="pt-2 border-t border-[var(--border-neutral)] space-y-2">
                  <div className="text-[10.5px] font-semibold uppercase text-[var(--text-secondary)]">
                    Researcher Verification Decision
                  </div>
                  <input
                    type="text"
                    value={verifyNote}
                    onChange={(e) => setVerifyNote(e.target.value)}
                    placeholder="Optional scholarly verification note..."
                    className="w-full h-8 px-2.5 rounded border border-[var(--border-neutral)] text-[11.5px]"
                  />
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={verifying}
                      onClick={() => handleVerifyEdgeDiscovery("ACCEPTED")}
                      className="flex-1 h-8 rounded bg-emerald-600 hover:bg-emerald-700 text-white text-[11.5px] font-medium inline-flex items-center justify-center gap-1 cursor-pointer disabled:opacity-50"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" /> Accept
                    </button>
                    <button
                      type="button"
                      disabled={verifying}
                      onClick={() => handleVerifyEdgeDiscovery("REJECTED")}
                      className="flex-1 h-8 rounded bg-red-600 hover:bg-red-700 text-white text-[11.5px] font-medium inline-flex items-center justify-center gap-1 cursor-pointer disabled:opacity-50"
                    >
                      <XCircle className="w-3.5 h-3.5" /> Reject
                    </button>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="my-auto text-center space-y-2 text-[12px] text-[var(--text-secondary)] p-4">
              <div className="font-semibold text-[var(--text-primary)]">Obsidian Inspector Panel</div>
              <p>
                Click any <strong>node</strong> to view its decoded Kannada text, numerical/phonetic sequences,
                English meaning, and connections.
              </p>
              <p>
                Click any <strong>relationship line</strong> to inspect why the connection exists and accept or reject candidate discoveries.
              </p>
              <p className="text-[11px]">
                Double-click a Śloka or Chakra node to jump directly to its digital decoding workspace.
              </p>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
