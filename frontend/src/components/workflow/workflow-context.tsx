"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  getCreator,
  getErrorMessage,
  listCampaignParticipations,
  listCampaigns,
  listCreators,
  listProfileSnapshots,
  type Campaign,
  type CreatorDetail,
  type MetricSnapshot,
} from "@/lib/api";

const STORAGE_KEY = "spendwise.workflow.v1";

export interface CreatorBundle {
  creator: CreatorDetail;
  snapshotByProfile: Record<string, MetricSnapshot | null>;
}

interface StoredWorkflow {
  activeCampaignId: string;
  selectedCreatorIds: string[];
}

interface WorkflowContextValue {
  hydrated: boolean;
  loadingData: boolean;
  dataError: string | null;
  campaigns: Campaign[];
  totalCampaigns: number;
  creatorBundles: CreatorBundle[];
  totalCreators: number;
  activeCampaignId: string;
  activeCampaign: Campaign | null;
  selectedCreatorIds: string[];
  setActiveCampaignId: (id: string) => void;
  setSelectedCreatorIds: (ids: string[]) => void;
  toggleCreatorId: (id: string) => void;
  loadParticipationsIntoSelection: (campaignId: string) => Promise<void>;
  clearWorkflow: () => void;
  refreshSharedData: () => Promise<void>;
  buildWorkflowHref: (path: string, overrides?: { campaignId?: string; creatorIds?: string[] }) => string;
}

const WorkflowContext = createContext<WorkflowContextValue | null>(null);

function readStorage(): StoredWorkflow {
  if (typeof window === "undefined") return { activeCampaignId: "", selectedCreatorIds: [] };
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return { activeCampaignId: "", selectedCreatorIds: [] };
    const parsed = JSON.parse(raw) as Partial<StoredWorkflow>;
    return {
      activeCampaignId: typeof parsed.activeCampaignId === "string" ? parsed.activeCampaignId : "",
      selectedCreatorIds: Array.isArray(parsed.selectedCreatorIds)
        ? parsed.selectedCreatorIds.filter((x): x is string => typeof x === "string" && x.length > 0)
        : [],
    };
  } catch {
    return { activeCampaignId: "", selectedCreatorIds: [] };
  }
}

function writeStorage(value: StoredWorkflow): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(value));
  } catch {
    // Ignore storage quota or private-mode failures.
  }
}

export function WorkflowProvider({ children }: { children: ReactNode }) {
  const [hydrated, setHydrated] = useState(false);
  const [activeCampaignId, setActiveCampaignIdState] = useState("");
  const [selectedCreatorIds, setSelectedCreatorIdsState] = useState<string[]>([]);

  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [totalCampaigns, setTotalCampaigns] = useState(0);
  const [creatorBundles, setCreatorBundles] = useState<CreatorBundle[]>([]);
  const [totalCreators, setTotalCreators] = useState(0);
  const [loadingData, setLoadingData] = useState(false);
  const [dataError, setDataError] = useState<string | null>(null);
  const [dataLoaded, setDataLoaded] = useState(false);
  const loadingRef = useRef(false);

  // Hydrate from sessionStorage once on client mount.
  useEffect(() => {
    const stored = readStorage();
    setActiveCampaignIdState(stored.activeCampaignId);
    setSelectedCreatorIdsState(stored.selectedCreatorIds);
    setHydrated(true);
  }, []);

  // Persist changes to sessionStorage after hydration.
  useEffect(() => {
    if (!hydrated) return;
    writeStorage({ activeCampaignId, selectedCreatorIds });
  }, [hydrated, activeCampaignId, selectedCreatorIds]);

  const setActiveCampaignId = useCallback((id: string) => {
    setActiveCampaignIdState(id);
  }, []);

  const setSelectedCreatorIds = useCallback((ids: string[]) => {
    const unique = Array.from(new Set(ids.filter(Boolean)));
    setSelectedCreatorIdsState(unique);
  }, []);

  const toggleCreatorId = useCallback((id: string) => {
    setSelectedCreatorIdsState((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  }, []);

  const clearWorkflow = useCallback(() => {
    setActiveCampaignIdState("");
    setSelectedCreatorIdsState([]);
  }, []);

  const loadParticipationsIntoSelection = useCallback(async (campaignId: string) => {
    if (!campaignId) return;
    try {
      const parts = await listCampaignParticipations(campaignId, { limit: 50 });
      if (parts.items.length > 0) {
        setSelectedCreatorIdsState(Array.from(new Set(parts.items.map((p) => p.creator_id))));
      }
    } catch {
      // Non-fatal: keep existing selection if participations cannot be fetched.
    }
  }, []);

  const refreshSharedData = useCallback(async () => {
    if (loadingRef.current) return;
    loadingRef.current = true;
    setLoadingData(true);
    setDataError(null);
    try {
      const [campRes, creatorRes] = await Promise.all([
        listCampaigns({ limit: 100, sort_by: "start_date", sort_order: "desc" }),
        listCreators({ is_active: true, limit: 40, sort_by: "display_name", sort_order: "asc" }),
      ]);
      setCampaigns(campRes.items);
      setTotalCampaigns(campRes.total);
      setTotalCreators(creatorRes.total);

      const loadedBundles = await Promise.all(
        creatorRes.items.slice(0, 25).map(async (c) => {
          const detail = await getCreator(c.id);
          const snapPairs = await Promise.all(
            detail.profiles.map(async (p) => {
              const res = await listProfileSnapshots(p.id, {
                limit: 1,
                sort_by: "captured_at",
                sort_order: "desc",
              });
              return [p.id, res.items[0] ?? null] as const;
            }),
          );
          return { creator: detail, snapshotByProfile: Object.fromEntries(snapPairs) };
        }),
      );
      setCreatorBundles(loadedBundles);
      setDataLoaded(true);
    } catch (err) {
      setDataError(getErrorMessage(err));
    } finally {
      loadingRef.current = false;
      setLoadingData(false);
    }
  }, []);

  // Load shared AI Studio data lazily when any consumer calls refreshSharedData or on first active campaign usage.
  useEffect(() => {
    if (!hydrated || dataLoaded) return;
    // Keep initial marketing/login page loads free of unnecessary API calls.
    if (typeof window === "undefined") return;
    const p = window.location.pathname;
    if (p.startsWith("/ai-studio") || p.startsWith("/ai-recommendations") || p.startsWith("/risk-analysis") || p.startsWith("/budget-optimization")) {
      void refreshSharedData();
    }
  }, [hydrated, dataLoaded, refreshSharedData]);

  // If URL carries ?campaign_id= or ?creators= while navigating directly to a page, sync once.
  useEffect(() => {
    if (!hydrated || typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    const campParam = params.get("campaign_id");
    const creatorsParam = params.get("creators");
    if (campParam) setActiveCampaignIdState(campParam);
    if (creatorsParam) {
      const parsed = creatorsParam.split(",").map((s) => s.trim()).filter(Boolean);
      if (parsed.length > 0) setSelectedCreatorIdsState(parsed);
    }
  }, [hydrated]);

  const activeCampaign = useMemo(
    () => campaigns.find((c) => c.id === activeCampaignId) ?? null,
    [campaigns, activeCampaignId],
  );

  const buildWorkflowHref = useCallback(
    (path: string, overrides?: { campaignId?: string; creatorIds?: string[] }) => {
      const params = new URLSearchParams();
      const cid = overrides?.campaignId ?? activeCampaignId;
      const cids = overrides?.creatorIds ?? selectedCreatorIds;
      if (cid) params.set("campaign_id", cid);
      if (cids.length > 0) params.set("creators", cids.join(","));
      const qs = params.toString();
      return qs ? `${path}?${qs}` : path;
    },
    [activeCampaignId, selectedCreatorIds],
  );

  const value = useMemo<WorkflowContextValue>(
    () => ({
      hydrated,
      loadingData,
      dataError,
      campaigns,
      totalCampaigns,
      creatorBundles,
      totalCreators,
      activeCampaignId,
      activeCampaign,
      selectedCreatorIds,
      setActiveCampaignId,
      setSelectedCreatorIds,
      toggleCreatorId,
      loadParticipationsIntoSelection,
      clearWorkflow,
      refreshSharedData,
      buildWorkflowHref,
    }),
    [
      hydrated,
      loadingData,
      dataError,
      campaigns,
      totalCampaigns,
      creatorBundles,
      totalCreators,
      activeCampaignId,
      activeCampaign,
      selectedCreatorIds,
      setActiveCampaignId,
      setSelectedCreatorIds,
      toggleCreatorId,
      loadParticipationsIntoSelection,
      clearWorkflow,
      refreshSharedData,
      buildWorkflowHref,
    ],
  );

  return <WorkflowContext.Provider value={value}>{children}</WorkflowContext.Provider>;
}

export function useWorkflow(): WorkflowContextValue {
  const ctx = useContext(WorkflowContext);
  if (!ctx) {
    throw new Error("useWorkflow must be used within a WorkflowProvider.");
  }
  return ctx;
}
