export interface UserResponseDto {
  id: string;
  email: string;
  firstName: string | null;
  lastName: string | null;
  affiliation: string | null;
  createdAt: string;
}

/** Any user's public profile - GET /users/{id}. */
export interface UserProfileDto {
  id: string;
  /** where to contact them */
  email: string;
  firstName: string | null;
  lastName: string | null;
  affiliation: string | null;
  createdAt: string;
}

export interface UpdateUserDto {
  firstName?: string;
  lastName?: string;
  affiliation?: string;
}
