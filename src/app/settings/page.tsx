"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Layers, Plus, Sliders, Trash2 } from "lucide-react";
import type { CustomAttribute, Pipeline, PipelineStage } from "@/frontend/types";

type PipelineWithStages = Pipeline & { stages: PipelineStage[] };

export default function SettingsPage() {
  const [pipelines, setPipelines] = useState<PipelineWithStages[]>([]);
  const [attributes, setAttributes] = useState<CustomAttribute[]>([]);

  // New Pipeline
  const [pipeName, setPipeName] = useState("");
  const [pipeRotting, setPipeRotting] = useState("14");

  // New Stage
  const [stagePipelineId, setStagePipelineId] = useState("");
  const [stageName, setStageName] = useState("");
  const [stageProb, setStageProb] = useState("35");
  const [stageColor, setStageColor] = useState("#0ea5e9");

  // New Custom Attribute
  const [attrLabel, setAttrLabel] = useState("");
  const [attrType, setAttrType] = useState<"text" | "number" | "select" | "date">("text");
  const [attrOptions, setAttrOptions] = useState("");

  const loadData = useCallback(async () => {
    const [pRes, aRes] = await Promise.all([
      fetch("/api/pipelines", { cache: "no-store" }),
      fetch("/api/attributes", { cache: "no-store" }),
    ]);
    const pList: PipelineWithStages[] = (await pRes.json()).pipelines || [];
    setPipelines(pList);
    setAttributes((await aRes.json()).attributes || []);
    if (pList[0] && !stagePipelineId) setStagePipelineId(String(pList[0].id));
  }, [stagePipelineId]);

  useEffect(() => {
    let active = true;
    Promise.all([
      fetch("/api/pipelines", { cache: "no-store" }).then((r) => r.json()),
      fetch("/api/attributes", { cache: "no-store" }).then((r) => r.json()),
    ]).then(([pJson, aJson]) => {
      if (!active) return;
      const pList: PipelineWithStages[] = pJson.pipelines || [];
      setPipelines(pList);
      setAttributes(aJson.attributes || []);
      if (pList[0]) setStagePipelineId((prev) => prev || String(pList[0].id));
    });
    return () => {
      active = false;
    };
  }, []);

  const handleCreatePipeline = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pipeName.trim()) return;
    await fetch("/api/pipelines", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: pipeName.trim(), rotting_days: Number(pipeRotting || 14) }),
    });
    setPipeName("");
    loadData();
  };

  const handleAddStage = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!stagePipelineId || !stageName.trim()) return;
    await fetch("/api/pipelines", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "add_stage",
        pipeline_id: Number(stagePipelineId),
        name: stageName.trim(),
        probability: Number(stageProb || 30),
        color: stageColor,
      }),
    });
    setStageName("");
    loadData();
  };

  const handleUpdateRotting = async (pipelineId: number, days: number) => {
    await fetch("/api/pipelines", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pipeline_id: pipelineId, rotting_days: days }),
    });
    loadData();
  };

  const handleCreateAttribute = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!attrLabel.trim()) return;
    await fetch("/api/attributes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        entity_type: "deal",
        label: attrLabel.trim(),
        field_type: attrType,
        options: attrOptions,
      }),
    });
    setAttrLabel("");
    setAttrOptions("");
    loadData();
  };

  const handleDeleteAttribute = async (id: number) => {
    await fetch(`/api/attributes?id=${id}`, { method: "DELETE" });
    loadData();
  };

  return (
    <div className="max-w-[1300px] mx-auto space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">CRM Configuration &amp; Customization</h1>
        <p className="text-xs text-slate-500">
          Krayin-inspired Pipeline Builder, Rotting Thresholds, and Dynamic Custom Attributes.
        </p>
      </div>

      {/* Pipelines & Stages */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-xs space-y-5">
        <div className="flex items-center gap-2 border-b border-slate-100 pb-3">
          <Layers className="w-4 h-4 text-blue-600" />
          <h2 className="text-sm font-bold text-slate-900">Sales Pipelines &amp; Stages</h2>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {pipelines.map((p) => (
            <div key={p.id} className="border border-slate-200 rounded-xl p-4 bg-slate-50/50 space-y-3">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-bold text-slate-900">{p.name}</h3>
                  <span className="text-[11px] text-slate-500">
                    {p.is_default ? "Default Pipeline" : "Secondary Pipeline"}
                  </span>
                </div>
                <div className="flex items-center gap-1.5 text-xs">
                  <span className="text-slate-500">Rotting Days:</span>
                  <input
                    type="number"
                    defaultValue={p.rotting_days}
                    onBlur={(e) => handleUpdateRotting(p.id, Number(e.target.value || 14))}
                    className="w-16 border border-slate-200 rounded px-2 py-1 text-xs bg-white font-semibold"
                  />
                </div>
              </div>

              <div className="flex flex-wrap gap-1.5">
                {p.stages.map((s) => (
                  <span
                    key={s.id}
                    className="inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded-lg bg-white border border-slate-200"
                  >
                    <span className="h-2 w-2 rounded-full" style={{ backgroundColor: s.color }} />
                    {s.name}
                    <span className="text-[10px] text-slate-400">{s.probability}%</span>
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 pt-2 border-t border-slate-100">
          <form onSubmit={handleCreatePipeline} className="flex flex-wrap items-center gap-2">
            <input
              required
              value={pipeName}
              onChange={(e) => setPipeName(e.target.value)}
              placeholder="New Pipeline Name..."
              className="flex-1 min-w-[160px] border border-slate-200 rounded-lg px-3 py-2 text-xs"
            />
            <input
              type="number"
              value={pipeRotting}
              onChange={(e) => setPipeRotting(e.target.value)}
              placeholder="Rotting days"
              className="w-24 border border-slate-200 rounded-lg px-3 py-2 text-xs"
            />
            <button type="submit" className="inline-flex items-center gap-1 bg-slate-900 text-white text-xs font-semibold px-3 py-2 rounded-lg">
              <Plus className="w-3.5 h-3.5" /> Add Pipeline
            </button>
          </form>

          <form onSubmit={handleAddStage} className="flex flex-wrap items-center gap-2">
            <select
              value={stagePipelineId}
              onChange={(e) => setStagePipelineId(e.target.value)}
              className="border border-slate-200 rounded-lg px-2.5 py-2 text-xs"
            >
              {pipelines.map((p) => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </select>
            <input
              required
              value={stageName}
              onChange={(e) => setStageName(e.target.value)}
              placeholder="New Stage Name"
              className="flex-1 min-w-[120px] border border-slate-200 rounded-lg px-3 py-2 text-xs"
            />
            <input
              type="number"
              value={stageProb}
              onChange={(e) => setStageProb(e.target.value)}
              className="w-16 border border-slate-200 rounded-lg px-2 py-2 text-xs"
              title="Probability %"
            />
            <input
              type="color"
              value={stageColor}
              onChange={(e) => setStageColor(e.target.value)}
              className="h-8 w-8 rounded border border-slate-200 cursor-pointer"
            />
            <button type="submit" className="inline-flex items-center gap-1 bg-blue-600 text-white text-xs font-semibold px-3 py-2 rounded-lg">
              <Plus className="w-3.5 h-3.5" /> Add Stage
            </button>
          </form>
        </div>
      </div>

      {/* Krayin Custom Attributes */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-xs space-y-4">
        <div className="flex items-center gap-2 border-b border-slate-100 pb-3">
          <Sliders className="w-4 h-4 text-indigo-600" />
          <h2 className="text-sm font-bold text-slate-900">Custom Deal Attributes (Dynamic Fields)</h2>
        </div>

        <div className="divide-y divide-slate-100">
          {attributes.map((attr) => (
            <div key={attr.id} className="py-2.5 flex items-center justify-between text-xs">
              <div>
                <span className="font-bold text-slate-900">{attr.label}</span>
                <span className="ml-2 font-mono text-slate-400">({attr.code})</span>
                <span className="ml-2 px-2 py-0.5 rounded bg-slate-100 text-slate-600 uppercase text-[10px] font-semibold">
                  {attr.field_type}
                </span>
              </div>
              <button
                onClick={() => handleDeleteAttribute(attr.id)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          ))}
        </div>

        <form onSubmit={handleCreateAttribute} className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100">
          <input
            required
            value={attrLabel}
            onChange={(e) => setAttrLabel(e.target.value)}
            placeholder="Field Label (e.g., Contract Term)"
            className="flex-1 min-w-[180px] border border-slate-200 rounded-lg px-3 py-2 text-xs"
          />
          <select
            value={attrType}
            onChange={(e) => setAttrType(e.target.value as "text" | "number" | "select" | "date")}
            className="border border-slate-200 rounded-lg px-3 py-2 text-xs"
          >
            <option value="text">Text</option>
            <option value="number">Number</option>
            <option value="select">Dropdown Select</option>
            <option value="date">Date</option>
          </select>
          {attrType === "select" && (
            <input
              value={attrOptions}
              onChange={(e) => setAttrOptions(e.target.value)}
              placeholder="Comma options: 1 Year, 2 Years, 3 Years"
              className="flex-1 min-w-[200px] border border-slate-200 rounded-lg px-3 py-2 text-xs"
            />
          )}
          <button type="submit" className="inline-flex items-center gap-1 bg-indigo-600 text-white text-xs font-semibold px-3.5 py-2 rounded-lg">
            <Plus className="w-3.5 h-3.5" /> Add Custom Field
          </button>
        </form>
      </div>
    </div>
  );
}
