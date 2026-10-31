import { apiClient } from '../client';
import type { UpdateUserDto, UserProfileDto, UserResponseDto } from './types';

const ENDPOINT = '/users';

export const usersService = {
  getProfile(id: string): Promise<UserProfileDto> {
    return apiClient.get(`${ENDPOINT}/${id}`);
  },

  updateMe(dto: UpdateUserDto): Promise<UserResponseDto> {
    return apiClient.patch(`${ENDPOINT}/me`, dto);
  },
};
