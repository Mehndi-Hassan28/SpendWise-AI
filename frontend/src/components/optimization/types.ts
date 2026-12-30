export type OptimizationConstraint = {
  id: string;
  label: string;
  limit: string;
  actual: string;
  status: "met" | "violated";
};

export type CreatorAllocation = {
  creatorId: string;
  name: string;
  followers: number;
  posts: number;
  costPerPost: number;
  totalCost: number;
  expectedReach: number;
  expectedConversions: number;
  tier: "micro" | "macro" | "mega";
};

export type AllocationCombination = {
  id: string;
  name: string;
  status: "feasible" | "infeasible";
  creatorCount: number;
  megaCreatorCount: number;
  totalCost: number;
  budgetRemaining: number;
  utilizationPercent: number;
  allocations: CreatorAllocation[];
  constraintChecks: OptimizationConstraint[];
};
