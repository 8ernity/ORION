export interface UserConfig {
  id: string;
  maxAttempts: number;
}

// Intentional type mismatch: string assigned to number
export const defaultConfig: UserConfig = {
  id: "default-user",
  maxAttempts: "unlimited",
};
