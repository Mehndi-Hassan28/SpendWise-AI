import type { AllocationCombination, OptimizationConstraint } from "@/components/optimization/types";

export const mockBudget = 1_000_000;

const feasibleChecks: OptimizationConstraint[] = [
  { id: "budget", label: "Total creator spend", actual: "₹8,50,000", limit: "₹10,00,000", status: "met" },
  { id: "creator-count", label: "Creator count", actual: "4", limit: "minimum 4", status: "met" },
  { id: "mega-count", label: "Mega creators (1M+ followers)", actual: "2", limit: "maximum 2", status: "met" },
  { id: "posts", label: "Posts per creator", actual: "maximum 3", limit: "maximum 3", status: "met" },
  { id: "creator-cap", label: "Highest single-creator budget share", actual: "30%", limit: "maximum 35%", status: "met" },
];

export const mockFeasibleCombination: AllocationCombination = {
  id: "combo-balanced-mock", name: "Balanced mix · example A", status: "feasible", creatorCount: 4, megaCreatorCount: 2,
  totalCost: 850_000, budgetRemaining: 150_000, utilizationPercent: 85, constraintChecks: feasibleChecks,
  allocations: [
    { creatorId: "creator_mock_101", name: "Creator 101", followers: 1_800_000, tier: "mega", posts: 2, costPerPost: 150_000, totalCost: 300_000, expectedReach: 420_000, expectedConversions: 480 },
    { creatorId: "creator_mock_102", name: "Creator 102", followers: 1_250_000, tier: "mega", posts: 2, costPerPost: 100_000, totalCost: 200_000, expectedReach: 310_000, expectedConversions: 350 },
    { creatorId: "creator_mock_103", name: "Creator 103", followers: 620_000, tier: "macro", posts: 2, costPerPost: 100_000, totalCost: 200_000, expectedReach: 170_000, expectedConversions: 190 },
    { creatorId: "creator_mock_104", name: "Creator 104", followers: 280_000, tier: "micro", posts: 3, costPerPost: 50_000, totalCost: 150_000, expectedReach: 95_000, expectedConversions: 110 },
  ],
};

export const mockInfeasibleCombination: AllocationCombination = {
  id: "combo-reach-mock", name: "Reach-led mix · example B", status: "infeasible", creatorCount: 4, megaCreatorCount: 3,
  totalCost: 1_080_000, budgetRemaining: -80_000, utilizationPercent: 108, allocations: [],
  constraintChecks: [
    { id: "budget", label: "Total creator spend", actual: "₹10,80,000", limit: "₹10,00,000", status: "violated" },
    { id: "creator-count", label: "Creator count", actual: "4", limit: "minimum 4", status: "met" },
    { id: "mega-count", label: "Mega creators (1M+ followers)", actual: "3", limit: "maximum 2", status: "violated" },
    { id: "posts", label: "Posts per creator", actual: "one creator has 4", limit: "maximum 3", status: "violated" },
    { id: "creator-cap", label: "Highest single-creator budget share", actual: "38%", limit: "maximum 35%", status: "violated" },
  ],
};

export const mockNoFeasibleConstraints: OptimizationConstraint[] = [
  { id: "budget", label: "Total creator spend", actual: "₹10,80,000", limit: "₹10,00,000", status: "violated" },
  { id: "mega-count", label: "Mega creators (1M+ followers)", actual: "3", limit: "maximum 2", status: "violated" },
  { id: "posts", label: "Posts per creator", actual: "one creator has 4", limit: "maximum 3", status: "violated" },
  { id: "creator-cap", label: "Highest single-creator budget share", actual: "38%", limit: "maximum 35%", status: "violated" },
];
