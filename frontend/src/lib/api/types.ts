import type { components } from './schema'

type Schemas = components['schemas']

export type HelpRequest = Schemas['RequestOut']
export type RequestPage = Schemas['RequestPage']
export type RequestDetail = Schemas['RequestDetail']
export type HistoryEntry = Schemas['HistoryEntry']
export type RequestPatch = Schemas['RequestPatch']
export type Camp = Schemas['CampOut']
export type Volunteer = Schemas['VolunteerOut']
export type Stats = Schemas['StatsOverview']
export type Counters = Schemas['Counters']
export type User = Schemas['UserOut']
export type Role = User['role']
export type Place = Schemas['PlaceOut']
export type PublicConfig = Schemas['PublicConfig']
export type FormSubmission = Schemas['FormSubmission']
export type IntakeStatus = Schemas['IntakeStatus']
