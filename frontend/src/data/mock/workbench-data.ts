export type MockCreator = {
  id: string;
  name: string;
  handle: string;
  category: string;
  initials: string;
  engagement: string;
  trend: "up" | "down";
  avatarTone: "one" | "two" | "three";
  followers: number;
  platform: string;
  rate: number;
};

export const mockCreators: MockCreator[] = [
  { id: "mock-101", name: "Amara Mitchell", handle: "@amarainbloom", category: "Lifestyle", initials: "AM", engagement: "8.42%", trend: "up", avatarTone: "one", followers: 284000, platform: "Instagram", rate: 125000 },
  { id: "mock-102", name: "Sofia Kim", handle: "@sofiaeatswell", category: "Food", initials: "SK", engagement: "7.86%", trend: "up", avatarTone: "two", followers: 192000, platform: "TikTok", rate: 98000 },
  { id: "mock-103", name: "Jules Bennett", handle: "@juleswanders", category: "Travel", initials: "JB", engagement: "7.21%", trend: "down", avatarTone: "three", followers: 1210000, platform: "Instagram", rate: 285000 },
  { id: "mock-104", name: "Noah Ellis", handle: "@noahmakes", category: "Lifestyle", initials: "NE", engagement: "5.94%", trend: "up", avatarTone: "one", followers: 86000, platform: "YouTube", rate: 72000 },
];

export type MockDashboardCampaign = { name: string; brand: string; initials: string; color: string; creators: number; spent: string; progress: number; status: "active" };
export const mockDashboardCampaigns: MockDashboardCampaign[] = [
  { name: "Summer essentials", brand: "Luma Beauty", initials: "L", color: "peach", creators: 8, spent: "$12,450", progress: 76, status: "active" },
  { name: "Everyday, elevated", brand: "Form & Field", initials: "F", color: "sage", creators: 5, spent: "$8,200", progress: 54, status: "active" },
  { name: "The daily ritual", brand: "Sunday Supply", initials: "S", color: "lavender", creators: 12, spent: "$6,840", progress: 88, status: "active" },
];

export type MockPerformanceRow = { creator: string; posts: number; reach: string; engagement: string; spend: string; status: string };
export const mockPerformanceRows: MockPerformanceRow[] = [
  { creator: "Amara Mitchell · mock-101", posts: 2, reach: "84,200", engagement: "8.42%", spend: "₹1,25,000", status: "Reported · mock" },
  { creator: "Sofia Kim · mock-102", posts: 3, reach: "72,800", engagement: "7.86%", spend: "₹1,96,000", status: "Reported · mock" },
  { creator: "Jules Bennett · mock-103", posts: 1, reach: "96,100", engagement: "7.21%", spend: "₹2,85,000", status: "Reported · mock" },
];
export const mockWeeklyReachBars = [46, 59, 42, 71, 64, 82, 58, 69, 91, 73, 84, 65];
export const mockSpendOverviewBars = [38, 52, 43, 66, 58, 74, 51, 69, 48, 84, 63, 77, 56, 91, 68, 82, 60, 75, 50, 69, 84, 59, 75, 93, 66, 81, 56, 73];
