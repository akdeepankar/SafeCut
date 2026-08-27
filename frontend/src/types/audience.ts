export interface AudienceProfile {
  profile_id: string;
  name: string;
  description: string;
  target_age_rating?: string;
  is_custom?: boolean;
  tagline?: string;
  icon?: string;
}

export const BUILTIN_AUDIENCE_PROFILES: AudienceProfile[] = [
  {
    profile_id: "FAMILY",
    name: "Family",
    tagline: "All ages & co-viewing",
    description: "Replaces intense intimacy, violence, and vulgarity with wholesome, story-preserving alternatives.",
    target_age_rating: "PG",
  },
  {
    profile_id: "KIDS",
    name: "Kids",
    tagline: "Under 10 audience",
    description: "Strictly filters all frightening moments, weapons, violence, and suggestive romance.",
    target_age_rating: "G",
  },
  {
    profile_id: "TEEN",
    name: "Teen",
    tagline: "Ages 13+",
    description: "Allows mild intensity and romance while moderating graphic content and severe profanity.",
    target_age_rating: "PG-13",
  },
  {
    profile_id: "AIRLINE",
    name: "Airline Edit",
    tagline: "Public / In-Flight",
    description: "Complies with in-flight public entertainment standards removing nudity, extreme violence, and sensitive themes.",
    target_age_rating: "In-Flight Safe",
  },
  {
    profile_id: "SCHOOL",
    name: "Classroom / Educational",
    tagline: "Academic & group setting",
    description: "Ensures content is strictly appropriate for classroom presentation and diverse student groups.",
    target_age_rating: "Educational",
  },
];
