export type Json =
  | string
  | number
  | boolean
  | null
  | { [key: string]: Json | undefined }
  | Json[]

export type Database = {
  graphql_public: {
    Tables: {
      [_ in never]: never
    }
    Views: {
      [_ in never]: never
    }
    Functions: {
      graphql: {
        Args: {
          extensions?: Json
          operationName?: string
          query?: string
          variables?: Json
        }
        Returns: Json
      }
    }
    Enums: {
      [_ in never]: never
    }
    CompositeTypes: {
      [_ in never]: never
    }
  }
  public: {
    Tables: {
      ad_placement_daily_stats: {
        Row: {
          clicks: number
          day: string
          impressions: number
          placement_id: string
          updated_at: string
        }
        Insert: {
          clicks?: number
          day: string
          impressions?: number
          placement_id: string
          updated_at?: string
        }
        Update: {
          clicks?: number
          day?: string
          impressions?: number
          placement_id?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "ad_placement_daily_stats_placement_id_fkey"
            columns: ["placement_id"]
            isOneToOne: false
            referencedRelation: "ad_placements"
            referencedColumns: ["id"]
          },
        ]
      }
      ad_placement_transitions: {
        Row: {
          actor: string | null
          at: string
          from_status: string
          id: string
          placement_id: string
          reason: string | null
          to_status: string
        }
        Insert: {
          actor?: string | null
          at?: string
          from_status: string
          id?: string
          placement_id: string
          reason?: string | null
          to_status: string
        }
        Update: {
          actor?: string | null
          at?: string
          from_status?: string
          id?: string
          placement_id?: string
          reason?: string | null
          to_status?: string
        }
        Relationships: [
          {
            foreignKeyName: "ad_placement_transitions_placement_id_fkey"
            columns: ["placement_id"]
            isOneToOne: false
            referencedRelation: "ad_placements"
            referencedColumns: ["id"]
          },
        ]
      }
      ad_placements: {
        Row: {
          advertiser_kind: string
          advertiser_name: string
          advertiser_vendor_id: string | null
          body: string | null
          created_at: string
          created_by: string | null
          cta_href: string
          cta_label: string | null
          enabled: boolean
          ends_at: string
          headline: string
          id: string
          image_public_id: string
          paid_amount_ngwee: number
          payment_reference: string | null
          placement_type: string
          priority: number
          starts_at: string
          status: string
          target_id: string | null
          target_kind: string | null
          updated_at: string
          updated_by: string | null
        }
        Insert: {
          advertiser_kind: string
          advertiser_name: string
          advertiser_vendor_id?: string | null
          body?: string | null
          created_at?: string
          created_by?: string | null
          cta_href: string
          cta_label?: string | null
          enabled?: boolean
          ends_at: string
          headline: string
          id?: string
          image_public_id: string
          paid_amount_ngwee?: number
          payment_reference?: string | null
          placement_type: string
          priority?: number
          starts_at: string
          status?: string
          target_id?: string | null
          target_kind?: string | null
          updated_at?: string
          updated_by?: string | null
        }
        Update: {
          advertiser_kind?: string
          advertiser_name?: string
          advertiser_vendor_id?: string | null
          body?: string | null
          created_at?: string
          created_by?: string | null
          cta_href?: string
          cta_label?: string | null
          enabled?: boolean
          ends_at?: string
          headline?: string
          id?: string
          image_public_id?: string
          paid_amount_ngwee?: number
          payment_reference?: string | null
          placement_type?: string
          priority?: number
          starts_at?: string
          status?: string
          target_id?: string | null
          target_kind?: string | null
          updated_at?: string
          updated_by?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "ad_placements_advertiser_vendor_id_fkey"
            columns: ["advertiser_vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "ad_placements_advertiser_vendor_id_fkey"
            columns: ["advertiser_vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      addresses: {
        Row: {
          address_type: string
          area_slug: string | null
          created_at: string
          id: string
          label: string | null
          landmark: string
          lat: number | null
          lng: number | null
          phone: string | null
          updated_at: string
          user_id: string
        }
        Insert: {
          address_type?: string
          area_slug?: string | null
          created_at?: string
          id?: string
          label?: string | null
          landmark: string
          lat?: number | null
          lng?: number | null
          phone?: string | null
          updated_at?: string
          user_id: string
        }
        Update: {
          address_type?: string
          area_slug?: string | null
          created_at?: string
          id?: string
          label?: string | null
          landmark?: string
          lat?: number | null
          lng?: number | null
          phone?: string | null
          updated_at?: string
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "addresses_area_slug_fkey"
            columns: ["area_slug"]
            isOneToOne: false
            referencedRelation: "areas"
            referencedColumns: ["slug"]
          },
        ]
      }
      admin_ai_cost_log: {
        Row: {
          action: string
          actor_id: string | null
          created_at: string
          detail: Json
          est_cost_usd_micros: number
          id: string
          kind: string
          model: string | null
          outcome: string
          units: number
        }
        Insert: {
          action: string
          actor_id?: string | null
          created_at?: string
          detail?: Json
          est_cost_usd_micros?: number
          id?: string
          kind: string
          model?: string | null
          outcome: string
          units?: number
        }
        Update: {
          action?: string
          actor_id?: string | null
          created_at?: string
          detail?: Json
          est_cost_usd_micros?: number
          id?: string
          kind?: string
          model?: string | null
          outcome?: string
          units?: number
        }
        Relationships: []
      }
      admin_ai_spend_monthly: {
        Row: {
          admin_reset_at: string | null
          killed_at: string | null
          month_key: string
          total_usd_micros: number
          updated_at: string
        }
        Insert: {
          admin_reset_at?: string | null
          killed_at?: string | null
          month_key: string
          total_usd_micros?: number
          updated_at?: string
        }
        Update: {
          admin_reset_at?: string | null
          killed_at?: string | null
          month_key?: string
          total_usd_micros?: number
          updated_at?: string
        }
        Relationships: []
      }
      admin_roles: {
        Row: {
          created_at: string
          key: string
          name: string
          permissions: string[]
          updated_at: string
        }
        Insert: {
          created_at?: string
          key: string
          name: string
          permissions?: string[]
          updated_at?: string
        }
        Update: {
          created_at?: string
          key?: string
          name?: string
          permissions?: string[]
          updated_at?: string
        }
        Relationships: []
      }
      admin_whatsapp_allowlist: {
        Row: {
          added_at: string
          added_by: string
          id: string
          phone: string
          profile_id: string
          revoked_at: string | null
        }
        Insert: {
          added_at?: string
          added_by: string
          id?: string
          phone: string
          profile_id: string
          revoked_at?: string | null
        }
        Update: {
          added_at?: string
          added_by?: string
          id?: string
          phone?: string
          profile_id?: string
          revoked_at?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "admin_whatsapp_allowlist_profile_id_fkey"
            columns: ["profile_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
        ]
      }
      ai_assist_spend_monthly: {
        Row: {
          admin_reset_at: string | null
          killed_at: string | null
          month_key: string
          total_usd_micros: number
          updated_at: string
        }
        Insert: {
          admin_reset_at?: string | null
          killed_at?: string | null
          month_key: string
          total_usd_micros?: number
          updated_at?: string
        }
        Update: {
          admin_reset_at?: string | null
          killed_at?: string | null
          month_key?: string
          total_usd_micros?: number
          updated_at?: string
        }
        Relationships: []
      }
      ai_assist_suggestions: {
        Row: {
          actor_id: string
          actor_role: string
          created_at: string
          decided_at: string | null
          id: string
          output: Json
          sources: Json
          status: string
          subject_kind: string
          subject_name: string
          vendor_id: string | null
          web_lookup: boolean
        }
        Insert: {
          actor_id: string
          actor_role: string
          created_at?: string
          decided_at?: string | null
          id?: string
          output?: Json
          sources?: Json
          status?: string
          subject_kind: string
          subject_name: string
          vendor_id?: string | null
          web_lookup?: boolean
        }
        Update: {
          actor_id?: string
          actor_role?: string
          created_at?: string
          decided_at?: string | null
          id?: string
          output?: Json
          sources?: Json
          status?: string
          subject_kind?: string
          subject_name?: string
          vendor_id?: string | null
          web_lookup?: boolean
        }
        Relationships: []
      }
      analytics_daily_rollup: {
        Row: {
          computed_at: string
          day: string
          dim_key: string
          dim_value: string
          metric: string
          sample_n: number
          value: number
        }
        Insert: {
          computed_at?: string
          day: string
          dim_key?: string
          dim_value?: string
          metric: string
          sample_n?: number
          value: number
        }
        Update: {
          computed_at?: string
          day?: string
          dim_key?: string
          dim_value?: string
          metric?: string
          sample_n?: number
          value?: number
        }
        Relationships: []
      }
      analytics_event_log: {
        Row: {
          anon_id: string | null
          client_ts: string | null
          entity_id: string | null
          entity_type: string | null
          event_id: string
          event_name: string
          event_version: number
          page_key: string | null
          props: Json
          received_at: string
          seq: number | null
          session_id: string | null
          source_app: string
          user_id: string | null
        }
        Insert: {
          anon_id?: string | null
          client_ts?: string | null
          entity_id?: string | null
          entity_type?: string | null
          event_id: string
          event_name: string
          event_version?: number
          page_key?: string | null
          props?: Json
          received_at?: string
          seq?: number | null
          session_id?: string | null
          source_app: string
          user_id?: string | null
        }
        Update: {
          anon_id?: string | null
          client_ts?: string | null
          entity_id?: string | null
          entity_type?: string | null
          event_id?: string
          event_name?: string
          event_version?: number
          page_key?: string | null
          props?: Json
          received_at?: string
          seq?: number | null
          session_id?: string | null
          source_app?: string
          user_id?: string | null
        }
        Relationships: []
      }
      analytics_events: {
        Row: {
          created_at: string
          entity_id: string | null
          entity_type: string | null
          event_type: string
          id: string
          props: Json
          session_id: string | null
          user_id: string | null
        }
        Insert: {
          created_at?: string
          entity_id?: string | null
          entity_type?: string | null
          event_type: string
          id?: string
          props?: Json
          session_id?: string | null
          user_id?: string | null
        }
        Update: {
          created_at?: string
          entity_id?: string | null
          entity_type?: string | null
          event_type?: string
          id?: string
          props?: Json
          session_id?: string | null
          user_id?: string | null
        }
        Relationships: []
      }
      analytics_rollup_runs: {
        Row: {
          day: string
          error: string | null
          finished_at: string | null
          rows: number
          started_at: string
          status: string
        }
        Insert: {
          day: string
          error?: string | null
          finished_at?: string | null
          rows?: number
          started_at?: string
          status: string
        }
        Update: {
          day?: string
          error?: string | null
          finished_at?: string | null
          rows?: number
          started_at?: string
          status?: string
        }
        Relationships: []
      }
      analytics_search_daily: {
        Row: {
          computed_at: string
          day: string
          normalized_term: string
          searches: number
          sessions: number | null
          unsessioned_searches: number
          zero_results: number
        }
        Insert: {
          computed_at?: string
          day: string
          normalized_term: string
          searches: number
          sessions?: number | null
          unsessioned_searches?: number
          zero_results: number
        }
        Update: {
          computed_at?: string
          day?: string
          normalized_term?: string
          searches?: number
          sessions?: number | null
          unsessioned_searches?: number
          zero_results?: number
        }
        Relationships: []
      }
      analytics_session_links: {
        Row: {
          linked_at: string
          session_id: string
          user_id: string
        }
        Insert: {
          linked_at?: string
          session_id: string
          user_id: string
        }
        Update: {
          linked_at?: string
          session_id?: string
          user_id?: string
        }
        Relationships: []
      }
      area_distances: {
        Row: {
          computed_at: string
          from_area: string
          manual_override: boolean
          minutes: number
          road_km: number
          source: string
          to_area: string
        }
        Insert: {
          computed_at?: string
          from_area: string
          manual_override?: boolean
          minutes: number
          road_km: number
          source: string
          to_area: string
        }
        Update: {
          computed_at?: string
          from_area?: string
          manual_override?: boolean
          minutes?: number
          road_km?: number
          source?: string
          to_area?: string
        }
        Relationships: [
          {
            foreignKeyName: "area_distances_from_area_fkey"
            columns: ["from_area"]
            isOneToOne: false
            referencedRelation: "areas"
            referencedColumns: ["slug"]
          },
          {
            foreignKeyName: "area_distances_to_area_fkey"
            columns: ["to_area"]
            isOneToOne: false
            referencedRelation: "areas"
            referencedColumns: ["slug"]
          },
        ]
      }
      areas: {
        Row: {
          active: boolean
          aliases: string[]
          centroid_source: string
          created_at: string
          lat: number
          lng: number
          name: string
          slug: string
          updated_at: string
          zone_key: string
        }
        Insert: {
          active?: boolean
          aliases?: string[]
          centroid_source?: string
          created_at?: string
          lat: number
          lng: number
          name: string
          slug: string
          updated_at?: string
          zone_key: string
        }
        Update: {
          active?: boolean
          aliases?: string[]
          centroid_source?: string
          created_at?: string
          lat?: number
          lng?: number
          name?: string
          slug?: string
          updated_at?: string
          zone_key?: string
        }
        Relationships: [
          {
            foreignKeyName: "areas_zone_key_fkey"
            columns: ["zone_key"]
            isOneToOne: false
            referencedRelation: "delivery_zones"
            referencedColumns: ["zone_key"]
          },
        ]
      }
      ask_answer_findings: {
        Row: {
          answer_id: string
          created_at: string
          details: Json
          entity_id: string | null
          entity_kind: string | null
          id: string
          reason: string
          rule: string
          severity: string
          vendor_id: string | null
        }
        Insert: {
          answer_id: string
          created_at?: string
          details?: Json
          entity_id?: string | null
          entity_kind?: string | null
          id?: string
          reason: string
          rule: string
          severity: string
          vendor_id?: string | null
        }
        Update: {
          answer_id?: string
          created_at?: string
          details?: Json
          entity_id?: string | null
          entity_kind?: string | null
          id?: string
          reason?: string
          rule?: string
          severity?: string
          vendor_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "ask_answer_findings_answer_id_fkey"
            columns: ["answer_id"]
            isOneToOne: false
            referencedRelation: "ask_answers"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "ask_answer_findings_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "ask_answer_findings_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      ask_answers: {
        Row: {
          answer_text: string
          audit_severity: string | null
          audit_status: string
          audited_at: string | null
          cached: boolean
          citations: Json
          created_at: string
          guest_key: string | null
          id: string
          intent: string | null
          locale: string | null
          model: string | null
          query: string
          refused: boolean
          source: string
          user_id: string | null
        }
        Insert: {
          answer_text: string
          audit_severity?: string | null
          audit_status?: string
          audited_at?: string | null
          cached?: boolean
          citations?: Json
          created_at?: string
          guest_key?: string | null
          id?: string
          intent?: string | null
          locale?: string | null
          model?: string | null
          query: string
          refused?: boolean
          source: string
          user_id?: string | null
        }
        Update: {
          answer_text?: string
          audit_severity?: string | null
          audit_status?: string
          audited_at?: string | null
          cached?: boolean
          citations?: Json
          created_at?: string
          guest_key?: string | null
          id?: string
          intent?: string | null
          locale?: string | null
          model?: string | null
          query?: string
          refused?: boolean
          source?: string
          user_id?: string | null
        }
        Relationships: []
      }
      ask_cache: {
        Row: {
          answer: Json
          cited_ids: string[]
          created_at: string
          expires_at: string
          normalized_query: string
        }
        Insert: {
          answer: Json
          cited_ids?: string[]
          created_at?: string
          expires_at: string
          normalized_query: string
        }
        Update: {
          answer?: Json
          cited_ids?: string[]
          created_at?: string
          expires_at?: string
          normalized_query?: string
        }
        Relationships: []
      }
      ask_spend_monthly: {
        Row: {
          admin_reset_at: string | null
          created_at: string
          killed_at: string | null
          month_key: string
          total_usd_micros: number
          updated_at: string
        }
        Insert: {
          admin_reset_at?: string | null
          created_at?: string
          killed_at?: string | null
          month_key: string
          total_usd_micros?: number
          updated_at?: string
        }
        Update: {
          admin_reset_at?: string | null
          created_at?: string
          killed_at?: string | null
          month_key?: string
          total_usd_micros?: number
          updated_at?: string
        }
        Relationships: []
      }
      ask_usage: {
        Row: {
          answered_at: string | null
          client_ip: unknown
          created_at: string
          day_key: string
          guest_key: string | null
          id: string
          model: string | null
          month_key: string
          question_hash: string | null
          status: string
          tokens: number
          usd_micros: number
          user_id: string | null
        }
        Insert: {
          answered_at?: string | null
          client_ip?: unknown
          created_at?: string
          day_key?: string
          guest_key?: string | null
          id?: string
          model?: string | null
          month_key: string
          question_hash?: string | null
          status?: string
          tokens?: number
          usd_micros?: number
          user_id?: string | null
        }
        Update: {
          answered_at?: string | null
          client_ip?: unknown
          created_at?: string
          day_key?: string
          guest_key?: string | null
          id?: string
          model?: string | null
          month_key?: string
          question_hash?: string | null
          status?: string
          tokens?: number
          usd_micros?: number
          user_id?: string | null
        }
        Relationships: []
      }
      ask_user_tiers: {
        Row: {
          created_at: string
          expires_at: string | null
          note: string | null
          tier: string
          updated_at: string
          user_id: string
        }
        Insert: {
          created_at?: string
          expires_at?: string | null
          note?: string | null
          tier?: string
          updated_at?: string
          user_id: string
        }
        Update: {
          created_at?: string
          expires_at?: string | null
          note?: string | null
          tier?: string
          updated_at?: string
          user_id?: string
        }
        Relationships: []
      }
      audit_log: {
        Row: {
          action: string
          actor: string | null
          actor_roles: string[] | null
          after: Json | null
          at: string
          before: Json | null
          entity_id: string | null
          entity_type: string
          id: string
          outcome: string
          reason: string | null
          request_id: string | null
        }
        Insert: {
          action: string
          actor?: string | null
          actor_roles?: string[] | null
          after?: Json | null
          at?: string
          before?: Json | null
          entity_id?: string | null
          entity_type: string
          id?: string
          outcome?: string
          reason?: string | null
          request_id?: string | null
        }
        Update: {
          action?: string
          actor?: string | null
          actor_roles?: string[] | null
          after?: Json | null
          at?: string
          before?: Json | null
          entity_id?: string | null
          entity_type?: string
          id?: string
          outcome?: string
          reason?: string | null
          request_id?: string | null
        }
        Relationships: []
      }
      beta_invites: {
        Row: {
          active: boolean
          capacity: number
          code: string
          created_at: string
          expires_at: string | null
          id: string
          note: string | null
          updated_at: string
          used_count: number
        }
        Insert: {
          active?: boolean
          capacity: number
          code: string
          created_at?: string
          expires_at?: string | null
          id?: string
          note?: string | null
          updated_at?: string
          used_count?: number
        }
        Update: {
          active?: boolean
          capacity?: number
          code?: string
          created_at?: string
          expires_at?: string | null
          id?: string
          note?: string | null
          updated_at?: string
          used_count?: number
        }
        Relationships: []
      }
      birthday_greetings: {
        Row: {
          coupon_id: string | null
          created_at: string
          greeting_year: number
          id: string
          user_id: string
        }
        Insert: {
          coupon_id?: string | null
          created_at?: string
          greeting_year: number
          id?: string
          user_id: string
        }
        Update: {
          coupon_id?: string | null
          created_at?: string
          greeting_year?: number
          id?: string
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "birthday_greetings_coupon_id_fkey"
            columns: ["coupon_id"]
            isOneToOne: false
            referencedRelation: "coupons"
            referencedColumns: ["id"]
          },
        ]
      }
      business_buyers: {
        Row: {
          created_at: string
          id: string
          legal_name: string
          registration_no: string
          reviewer_notes: string | null
          status: string
          tpin: string | null
          updated_at: string
          user_id: string
          verified_at: string | null
        }
        Insert: {
          created_at?: string
          id?: string
          legal_name: string
          registration_no: string
          reviewer_notes?: string | null
          status?: string
          tpin?: string | null
          updated_at?: string
          user_id: string
          verified_at?: string | null
        }
        Update: {
          created_at?: string
          id?: string
          legal_name?: string
          registration_no?: string
          reviewer_notes?: string | null
          status?: string
          tpin?: string | null
          updated_at?: string
          user_id?: string
          verified_at?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "business_buyers_user_id_fkey"
            columns: ["user_id"]
            isOneToOne: true
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
        ]
      }
      cart_add_requests: {
        Row: {
          cart_id: string
          created_at: string
          idempotency_key: string
          request_body: Json
        }
        Insert: {
          cart_id: string
          created_at?: string
          idempotency_key: string
          request_body: Json
        }
        Update: {
          cart_id?: string
          created_at?: string
          idempotency_key?: string
          request_body?: Json
        }
        Relationships: [
          {
            foreignKeyName: "cart_add_requests_cart_id_fkey"
            columns: ["cart_id"]
            isOneToOne: false
            referencedRelation: "carts"
            referencedColumns: ["id"]
          },
        ]
      }
      cart_items: {
        Row: {
          cart_id: string
          created_at: string
          id: string
          listing_id: string
          listing_variant_id: string | null
          pickup_location_id: string | null
          qty: number
          rfq_thread_id: string | null
          unit_price_ngwee: number
          updated_at: string
          wholesale: boolean
        }
        Insert: {
          cart_id: string
          created_at?: string
          id?: string
          listing_id: string
          listing_variant_id?: string | null
          pickup_location_id?: string | null
          qty: number
          rfq_thread_id?: string | null
          unit_price_ngwee: number
          updated_at?: string
          wholesale?: boolean
        }
        Update: {
          cart_id?: string
          created_at?: string
          id?: string
          listing_id?: string
          listing_variant_id?: string | null
          pickup_location_id?: string | null
          qty?: number
          rfq_thread_id?: string | null
          unit_price_ngwee?: number
          updated_at?: string
          wholesale?: boolean
        }
        Relationships: [
          {
            foreignKeyName: "cart_items_cart_id_fkey"
            columns: ["cart_id"]
            isOneToOne: false
            referencedRelation: "carts"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "cart_items_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "cart_items_listing_variant_id_fkey"
            columns: ["listing_variant_id"]
            isOneToOne: false
            referencedRelation: "vendor_listing_variants"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "cart_items_pickup_location_id_fkey"
            columns: ["pickup_location_id"]
            isOneToOne: false
            referencedRelation: "vendor_locations"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "cart_items_rfq_thread_id_fkey"
            columns: ["rfq_thread_id"]
            isOneToOne: false
            referencedRelation: "rfq_threads"
            referencedColumns: ["id"]
          },
        ]
      }
      cart_merge_receipts: {
        Row: {
          created_at: string
          guest_cart_id: string
          resolution: Json
          source_items: Json
          user_cart_id: string
          user_id: string
        }
        Insert: {
          created_at?: string
          guest_cart_id: string
          resolution?: Json
          source_items: Json
          user_cart_id: string
          user_id: string
        }
        Update: {
          created_at?: string
          guest_cart_id?: string
          resolution?: Json
          source_items?: Json
          user_cart_id?: string
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "cart_merge_receipts_guest_cart_id_fkey"
            columns: ["guest_cart_id"]
            isOneToOne: true
            referencedRelation: "carts"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "cart_merge_receipts_user_cart_id_fkey"
            columns: ["user_cart_id"]
            isOneToOne: false
            referencedRelation: "carts"
            referencedColumns: ["id"]
          },
        ]
      }
      cart_ticket_items: {
        Row: {
          attendee_names: Json | null
          cart_id: string
          created_at: string
          event_id: string
          id: string
          instance_id: string
          qty: number
          ticket_type_id: string
          updated_at: string
        }
        Insert: {
          attendee_names?: Json | null
          cart_id: string
          created_at?: string
          event_id: string
          id?: string
          instance_id: string
          qty: number
          ticket_type_id: string
          updated_at?: string
        }
        Update: {
          attendee_names?: Json | null
          cart_id?: string
          created_at?: string
          event_id?: string
          id?: string
          instance_id?: string
          qty?: number
          ticket_type_id?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "cart_ticket_items_cart_id_fkey"
            columns: ["cart_id"]
            isOneToOne: false
            referencedRelation: "carts"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "cart_ticket_items_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "cart_ticket_items_instance_id_fkey"
            columns: ["instance_id"]
            isOneToOne: false
            referencedRelation: "event_instances"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "cart_ticket_items_ticket_type_id_fkey"
            columns: ["ticket_type_id"]
            isOneToOne: false
            referencedRelation: "ticket_types"
            referencedColumns: ["id"]
          },
        ]
      }
      carts: {
        Row: {
          created_at: string
          guest_token: string | null
          id: string
          status: string
          updated_at: string
          user_id: string | null
        }
        Insert: {
          created_at?: string
          guest_token?: string | null
          id?: string
          status?: string
          updated_at?: string
          user_id?: string | null
        }
        Update: {
          created_at?: string
          guest_token?: string | null
          id?: string
          status?: string
          updated_at?: string
          user_id?: string | null
        }
        Relationships: []
      }
      catalog_moderation_holds: {
        Row: {
          action: string
          actor: string | null
          created_at: string
          entity_id: string
          entity_kind: string
          from_status: string
          id: string
          reason: string
          release_reason: string | null
          released_at: string | null
          released_by: string | null
          updated_at: string
        }
        Insert: {
          action: string
          actor?: string | null
          created_at?: string
          entity_id: string
          entity_kind: string
          from_status: string
          id?: string
          reason: string
          release_reason?: string | null
          released_at?: string | null
          released_by?: string | null
          updated_at?: string
        }
        Update: {
          action?: string
          actor?: string | null
          created_at?: string
          entity_id?: string
          entity_kind?: string
          from_status?: string
          id?: string
          reason?: string
          release_reason?: string | null
          released_at?: string | null
          released_by?: string | null
          updated_at?: string
        }
        Relationships: []
      }
      categories: {
        Row: {
          commission_key: string
          created_at: string
          icon: string | null
          id: string
          image_alt: string | null
          image_public_id: string | null
          name: string
          parent_id: string | null
          path: string
          position: number
          prohibited: boolean
          show_in_customer: boolean
          show_in_vendor: boolean
          slug: string
          status: Database["public"]["Enums"]["taxonomy_status"]
          umbrella: Database["public"]["Enums"]["taxonomy_umbrella"]
          updated_at: string
          updated_by: string | null
          vat_flag: boolean
        }
        Insert: {
          commission_key: string
          created_at?: string
          icon?: string | null
          id?: string
          image_alt?: string | null
          image_public_id?: string | null
          name: string
          parent_id?: string | null
          path: string
          position?: number
          prohibited?: boolean
          show_in_customer?: boolean
          show_in_vendor?: boolean
          slug: string
          status?: Database["public"]["Enums"]["taxonomy_status"]
          umbrella?: Database["public"]["Enums"]["taxonomy_umbrella"]
          updated_at?: string
          updated_by?: string | null
          vat_flag?: boolean
        }
        Update: {
          commission_key?: string
          created_at?: string
          icon?: string | null
          id?: string
          image_alt?: string | null
          image_public_id?: string | null
          name?: string
          parent_id?: string | null
          path?: string
          position?: number
          prohibited?: boolean
          show_in_customer?: boolean
          show_in_vendor?: boolean
          slug?: string
          status?: Database["public"]["Enums"]["taxonomy_status"]
          umbrella?: Database["public"]["Enums"]["taxonomy_umbrella"]
          updated_at?: string
          updated_by?: string | null
          vat_flag?: boolean
        }
        Relationships: [
          {
            foreignKeyName: "categories_parent_id_fkey"
            columns: ["parent_id"]
            isOneToOne: false
            referencedRelation: "categories"
            referencedColumns: ["id"]
          },
        ]
      }
      category_presentations: {
        Row: {
          banner_description_i18n: Json
          banner_description_native_review: Json
          banner_public_id: string | null
          banner_title_i18n: Json
          banner_title_native_review: Json
          category_id: string
          created_at: string
          icon_public_id: string | null
          updated_at: string
          updated_by: string | null
        }
        Insert: {
          banner_description_i18n?: Json
          banner_description_native_review?: Json
          banner_public_id?: string | null
          banner_title_i18n?: Json
          banner_title_native_review?: Json
          category_id: string
          created_at?: string
          icon_public_id?: string | null
          updated_at?: string
          updated_by?: string | null
        }
        Update: {
          banner_description_i18n?: Json
          banner_description_native_review?: Json
          banner_public_id?: string | null
          banner_title_i18n?: Json
          banner_title_native_review?: Json
          category_id?: string
          created_at?: string
          icon_public_id?: string | null
          updated_at?: string
          updated_by?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "category_presentations_category_id_fkey"
            columns: ["category_id"]
            isOneToOne: true
            referencedRelation: "categories"
            referencedColumns: ["id"]
          },
        ]
      }
      category_product_policies: {
        Row: {
          allowed_product_classes: string[]
          category_id: string
          enabled: boolean
          evidence_requirements: Json
          high_risk: boolean
          minimum_kyc_tier: number | null
          phase: number
          required_licence_types: string[]
          updated_at: string
        }
        Insert: {
          allowed_product_classes?: string[]
          category_id: string
          enabled?: boolean
          evidence_requirements?: Json
          high_risk?: boolean
          minimum_kyc_tier?: number | null
          phase: number
          required_licence_types?: string[]
          updated_at?: string
        }
        Update: {
          allowed_product_classes?: string[]
          category_id?: string
          enabled?: boolean
          evidence_requirements?: Json
          high_risk?: boolean
          minimum_kyc_tier?: number | null
          phase?: number
          required_licence_types?: string[]
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "category_product_policies_category_id_fkey"
            columns: ["category_id"]
            isOneToOne: true
            referencedRelation: "categories"
            referencedColumns: ["id"]
          },
        ]
      }
      chat_messages: {
        Row: {
          body: string | null
          card: Json | null
          created_at: string
          id: string
          kind: string
          sender: string
          thread_id: string
        }
        Insert: {
          body?: string | null
          card?: Json | null
          created_at?: string
          id?: string
          kind: string
          sender: string
          thread_id: string
        }
        Update: {
          body?: string | null
          card?: Json | null
          created_at?: string
          id?: string
          kind?: string
          sender?: string
          thread_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "chat_messages_thread_id_fkey"
            columns: ["thread_id"]
            isOneToOne: false
            referencedRelation: "chat_threads"
            referencedColumns: ["id"]
          },
        ]
      }
      chat_threads: {
        Row: {
          created_at: string
          id: string
          last_message_at: string | null
          user_a: string
          user_b: string
        }
        Insert: {
          created_at?: string
          id?: string
          last_message_at?: string | null
          user_a: string
          user_b: string
        }
        Update: {
          created_at?: string
          id?: string
          last_message_at?: string | null
          user_a?: string
          user_b?: string
        }
        Relationships: []
      }
      checkout_groups: {
        Row: {
          contact_phone: string | null
          coupon_code: string | null
          coupon_id: string | null
          created_at: string
          customer_id: string
          delivery_fee_ngwee: number
          discount_ngwee: number
          fulfilment_choices: Json | null
          id: string
          idempotency_key: string
          platform_fee_ngwee: number
          status: string
          subtotal_ngwee: number
          total_ngwee: number
          updated_at: string
        }
        Insert: {
          contact_phone?: string | null
          coupon_code?: string | null
          coupon_id?: string | null
          created_at?: string
          customer_id: string
          delivery_fee_ngwee: number
          discount_ngwee?: number
          fulfilment_choices?: Json | null
          id?: string
          idempotency_key: string
          platform_fee_ngwee?: number
          status?: string
          subtotal_ngwee: number
          total_ngwee: number
          updated_at?: string
        }
        Update: {
          contact_phone?: string | null
          coupon_code?: string | null
          coupon_id?: string | null
          created_at?: string
          customer_id?: string
          delivery_fee_ngwee?: number
          discount_ngwee?: number
          fulfilment_choices?: Json | null
          id?: string
          idempotency_key?: string
          platform_fee_ngwee?: number
          status?: string
          subtotal_ngwee?: number
          total_ngwee?: number
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "checkout_groups_coupon_id_fkey"
            columns: ["coupon_id"]
            isOneToOne: false
            referencedRelation: "coupons"
            referencedColumns: ["id"]
          },
        ]
      }
      checkout_ticket_holds: {
        Row: {
          cart_ticket_item_id: string
          checkout_group_id: string
          created_at: string
          event_id: string
          id: string
          instance_id: string
          order_id: string | null
          organiser_vendor_id: string
          qty: number
          status: string
          ticket_ids: string[]
          ticket_type_id: string
          updated_at: string
        }
        Insert: {
          cart_ticket_item_id: string
          checkout_group_id: string
          created_at?: string
          event_id: string
          id?: string
          instance_id: string
          order_id?: string | null
          organiser_vendor_id: string
          qty: number
          status?: string
          ticket_ids: string[]
          ticket_type_id: string
          updated_at?: string
        }
        Update: {
          cart_ticket_item_id?: string
          checkout_group_id?: string
          created_at?: string
          event_id?: string
          id?: string
          instance_id?: string
          order_id?: string | null
          organiser_vendor_id?: string
          qty?: number
          status?: string
          ticket_ids?: string[]
          ticket_type_id?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "checkout_ticket_holds_checkout_group_id_fkey"
            columns: ["checkout_group_id"]
            isOneToOne: false
            referencedRelation: "checkout_groups"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "checkout_ticket_holds_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "checkout_ticket_holds_instance_id_fkey"
            columns: ["instance_id"]
            isOneToOne: false
            referencedRelation: "event_instances"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "checkout_ticket_holds_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "checkout_ticket_holds_organiser_vendor_id_fkey"
            columns: ["organiser_vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "checkout_ticket_holds_organiser_vendor_id_fkey"
            columns: ["organiser_vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "checkout_ticket_holds_ticket_type_id_fkey"
            columns: ["ticket_type_id"]
            isOneToOne: false
            referencedRelation: "ticket_types"
            referencedColumns: ["id"]
          },
        ]
      }
      clip_comments: {
        Row: {
          author_id: string
          body: string
          clip_id: string
          created_at: string
          id: string
          status: string
          updated_at: string
        }
        Insert: {
          author_id: string
          body: string
          clip_id: string
          created_at?: string
          id?: string
          status?: string
          updated_at?: string
        }
        Update: {
          author_id?: string
          body?: string
          clip_id?: string
          created_at?: string
          id?: string
          status?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "clip_comments_author_id_fkey"
            columns: ["author_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "clip_comments_clip_id_fkey"
            columns: ["clip_id"]
            isOneToOne: false
            referencedRelation: "video_clips"
            referencedColumns: ["id"]
          },
        ]
      }
      clip_likes: {
        Row: {
          clip_id: string
          created_at: string
          user_id: string
        }
        Insert: {
          clip_id: string
          created_at?: string
          user_id: string
        }
        Update: {
          clip_id?: string
          created_at?: string
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "clip_likes_clip_id_fkey"
            columns: ["clip_id"]
            isOneToOne: false
            referencedRelation: "video_clips"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "clip_likes_user_id_fkey"
            columns: ["user_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
        ]
      }
      clip_pilot_vendors: {
        Row: {
          added_by: string | null
          created_at: string
          note: string | null
          vendor_id: string
        }
        Insert: {
          added_by?: string | null
          created_at?: string
          note?: string | null
          vendor_id: string
        }
        Update: {
          added_by?: string | null
          created_at?: string
          note?: string | null
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "clip_pilot_vendors_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: true
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "clip_pilot_vendors_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: true
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      clip_products: {
        Row: {
          clip_id: string
          created_at: string
          id: string
          listing_id: string
          sort_order: number
        }
        Insert: {
          clip_id: string
          created_at?: string
          id?: string
          listing_id: string
          sort_order?: number
        }
        Update: {
          clip_id?: string
          created_at?: string
          id?: string
          listing_id?: string
          sort_order?: number
        }
        Relationships: [
          {
            foreignKeyName: "clip_products_clip_id_fkey"
            columns: ["clip_id"]
            isOneToOne: false
            referencedRelation: "video_clips"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "clip_products_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
        ]
      }
      clip_reports: {
        Row: {
          clip_id: string
          created_at: string
          id: string
          reason: string
          reporter_id: string
        }
        Insert: {
          clip_id: string
          created_at?: string
          id?: string
          reason: string
          reporter_id: string
        }
        Update: {
          clip_id?: string
          created_at?: string
          id?: string
          reason?: string
          reporter_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "clip_reports_clip_id_fkey"
            columns: ["clip_id"]
            isOneToOne: false
            referencedRelation: "video_clips"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "clip_reports_reporter_id_fkey"
            columns: ["reporter_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
        ]
      }
      clip_spend_monthly: {
        Row: {
          admin_reset_at: string | null
          bytes_served: number
          clips_transcoded: number
          created_at: string
          killed_at: string | null
          month_key: string
          total_usd_micros: number
          updated_at: string
        }
        Insert: {
          admin_reset_at?: string | null
          bytes_served?: number
          clips_transcoded?: number
          created_at?: string
          killed_at?: string | null
          month_key: string
          total_usd_micros?: number
          updated_at?: string
        }
        Update: {
          admin_reset_at?: string | null
          bytes_served?: number
          clips_transcoded?: number
          created_at?: string
          killed_at?: string | null
          month_key?: string
          total_usd_micros?: number
          updated_at?: string
        }
        Relationships: []
      }
      clip_views: {
        Row: {
          clip_id: string
          created_at: string
          id: string
          user_id: string
          viewed_on: string
        }
        Insert: {
          clip_id: string
          created_at?: string
          id?: string
          user_id: string
          viewed_on?: string
        }
        Update: {
          clip_id?: string
          created_at?: string
          id?: string
          user_id?: string
          viewed_on?: string
        }
        Relationships: [
          {
            foreignKeyName: "clip_views_clip_id_fkey"
            columns: ["clip_id"]
            isOneToOne: false
            referencedRelation: "video_clips"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "clip_views_user_id_fkey"
            columns: ["user_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
        ]
      }
      commission_rates: {
        Row: {
          category_key: string
          created_at: string
          rate_bps: number
          updated_at: string
        }
        Insert: {
          category_key: string
          created_at?: string
          rate_bps: number
          updated_at?: string
        }
        Update: {
          category_key?: string
          created_at?: string
          rate_bps?: number
          updated_at?: string
        }
        Relationships: []
      }
      config_audit: {
        Row: {
          actor: string | null
          after: Json | null
          at: string
          before: Json | null
          id: string
          row_key: string
          table_name: string
        }
        Insert: {
          actor?: string | null
          after?: Json | null
          at?: string
          before?: Json | null
          id?: string
          row_key: string
          table_name: string
        }
        Update: {
          actor?: string | null
          after?: Json | null
          at?: string
          before?: Json | null
          id?: string
          row_key?: string
          table_name?: string
        }
        Relationships: []
      }
      contact_blocks: {
        Row: {
          blocked: string
          blocker: string
          created_at: string
        }
        Insert: {
          blocked: string
          blocker: string
          created_at?: string
        }
        Update: {
          blocked?: string
          blocker?: string
          created_at?: string
        }
        Relationships: []
      }
      contact_requests: {
        Row: {
          created_at: string
          decided_at: string | null
          from_user: string
          id: string
          note: string | null
          status: string
          to_user: string
        }
        Insert: {
          created_at?: string
          decided_at?: string | null
          from_user: string
          id?: string
          note?: string | null
          status?: string
          to_user: string
        }
        Update: {
          created_at?: string
          decided_at?: string | null
          from_user?: string
          id?: string
          note?: string | null
          status?: string
          to_user?: string
        }
        Relationships: []
      }
      contacts: {
        Row: {
          created_at: string
          user_a: string
          user_b: string
        }
        Insert: {
          created_at?: string
          user_a: string
          user_b: string
        }
        Update: {
          created_at?: string
          user_a?: string
          user_b?: string
        }
        Relationships: []
      }
      coupon_redemptions: {
        Row: {
          applied_at: string | null
          budget_month: string | null
          checkout_group_id: string
          coupon_id: string
          created_at: string
          discount_ngwee: number
          funder: string
          id: string
          released_at: string | null
          status: string
          user_id: string
        }
        Insert: {
          applied_at?: string | null
          budget_month?: string | null
          checkout_group_id: string
          coupon_id: string
          created_at?: string
          discount_ngwee: number
          funder: string
          id?: string
          released_at?: string | null
          status?: string
          user_id: string
        }
        Update: {
          applied_at?: string | null
          budget_month?: string | null
          checkout_group_id?: string
          coupon_id?: string
          created_at?: string
          discount_ngwee?: number
          funder?: string
          id?: string
          released_at?: string | null
          status?: string
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "coupon_redemptions_checkout_group_id_fkey"
            columns: ["checkout_group_id"]
            isOneToOne: false
            referencedRelation: "checkout_groups"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "coupon_redemptions_coupon_id_fkey"
            columns: ["coupon_id"]
            isOneToOne: false
            referencedRelation: "coupons"
            referencedColumns: ["id"]
          },
        ]
      }
      coupons: {
        Row: {
          amount_ngwee: number | null
          code: string
          created_at: string
          created_by: string | null
          ends_at: string | null
          funder: string
          id: string
          kind: string
          max_discount_ngwee: number | null
          min_spend_ngwee: number
          per_user_limit: number
          percent_bps: number | null
          personal_user_id: string | null
          scope: string
          scope_category_id: string | null
          scope_listing_id: string | null
          scope_vendor_id: string | null
          source: string
          starts_at: string
          status: string
          title: string | null
          total_limit: number | null
          updated_at: string
          uses_count: number
          vendor_id: string | null
        }
        Insert: {
          amount_ngwee?: number | null
          code: string
          created_at?: string
          created_by?: string | null
          ends_at?: string | null
          funder: string
          id?: string
          kind: string
          max_discount_ngwee?: number | null
          min_spend_ngwee?: number
          per_user_limit?: number
          percent_bps?: number | null
          personal_user_id?: string | null
          scope?: string
          scope_category_id?: string | null
          scope_listing_id?: string | null
          scope_vendor_id?: string | null
          source?: string
          starts_at: string
          status?: string
          title?: string | null
          total_limit?: number | null
          updated_at?: string
          uses_count?: number
          vendor_id?: string | null
        }
        Update: {
          amount_ngwee?: number | null
          code?: string
          created_at?: string
          created_by?: string | null
          ends_at?: string | null
          funder?: string
          id?: string
          kind?: string
          max_discount_ngwee?: number | null
          min_spend_ngwee?: number
          per_user_limit?: number
          percent_bps?: number | null
          personal_user_id?: string | null
          scope?: string
          scope_category_id?: string | null
          scope_listing_id?: string | null
          scope_vendor_id?: string | null
          source?: string
          starts_at?: string
          status?: string
          title?: string | null
          total_limit?: number | null
          updated_at?: string
          uses_count?: number
          vendor_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "coupons_scope_category_id_fkey"
            columns: ["scope_category_id"]
            isOneToOne: false
            referencedRelation: "categories"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "coupons_scope_listing_id_fkey"
            columns: ["scope_listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "coupons_scope_vendor_id_fkey"
            columns: ["scope_vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "coupons_scope_vendor_id_fkey"
            columns: ["scope_vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "coupons_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "coupons_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      courier_partner_zones: {
        Row: {
          courier_partner_id: string
          created_at: string
          price_ngwee: number | null
          updated_at: string
          zone_key: string
        }
        Insert: {
          courier_partner_id: string
          created_at?: string
          price_ngwee?: number | null
          updated_at?: string
          zone_key: string
        }
        Update: {
          courier_partner_id?: string
          created_at?: string
          price_ngwee?: number | null
          updated_at?: string
          zone_key?: string
        }
        Relationships: [
          {
            foreignKeyName: "courier_partner_zones_courier_partner_id_fkey"
            columns: ["courier_partner_id"]
            isOneToOne: false
            referencedRelation: "courier_partners"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "courier_partner_zones_zone_key_fkey"
            columns: ["zone_key"]
            isOneToOne: false
            referencedRelation: "delivery_zones"
            referencedColumns: ["zone_key"]
          },
        ]
      }
      courier_partners: {
        Row: {
          active: boolean
          contact_email: string | null
          contact_whatsapp_e164: string | null
          created_at: string
          id: string
          integration_kind: string
          name: string
          notes: string | null
          updated_at: string
        }
        Insert: {
          active?: boolean
          contact_email?: string | null
          contact_whatsapp_e164?: string | null
          created_at?: string
          id?: string
          integration_kind?: string
          name: string
          notes?: string | null
          updated_at?: string
        }
        Update: {
          active?: boolean
          contact_email?: string | null
          contact_whatsapp_e164?: string | null
          created_at?: string
          id?: string
          integration_kind?: string
          name?: string
          notes?: string | null
          updated_at?: string
        }
        Relationships: []
      }
      courier_remittances: {
        Row: {
          amount_ngwee: number
          courier_partner_id: string
          created_at: string
          id: string
          method: string
          note: string | null
          received_at: string
          recorded_by: string | null
          reference: string
        }
        Insert: {
          amount_ngwee: number
          courier_partner_id: string
          created_at?: string
          id?: string
          method: string
          note?: string | null
          received_at?: string
          recorded_by?: string | null
          reference: string
        }
        Update: {
          amount_ngwee?: number
          courier_partner_id?: string
          created_at?: string
          id?: string
          method?: string
          note?: string | null
          received_at?: string
          recorded_by?: string | null
          reference?: string
        }
        Relationships: [
          {
            foreignKeyName: "courier_remittances_courier_partner_id_fkey"
            columns: ["courier_partner_id"]
            isOneToOne: false
            referencedRelation: "courier_partners"
            referencedColumns: ["id"]
          },
        ]
      }
      delivery_price_shadow_log: {
        Row: {
          area_fee_ngwee: number | null
          charged_fee_ngwee: number
          checkout_group_id: string | null
          created_at: string
          customer_area: string | null
          id: string
          mode: string
          outcome: string
          pickups: number
          rain_mode: boolean
          route_km: number | null
          time_band: string | null
          vendor_areas: string[]
        }
        Insert: {
          area_fee_ngwee?: number | null
          charged_fee_ngwee: number
          checkout_group_id?: string | null
          created_at?: string
          customer_area?: string | null
          id?: string
          mode: string
          outcome: string
          pickups?: number
          rain_mode?: boolean
          route_km?: number | null
          time_band?: string | null
          vendor_areas?: string[]
        }
        Update: {
          area_fee_ngwee?: number | null
          charged_fee_ngwee?: number
          checkout_group_id?: string | null
          created_at?: string
          customer_area?: string | null
          id?: string
          mode?: string
          outcome?: string
          pickups?: number
          rain_mode?: boolean
          route_km?: number | null
          time_band?: string | null
          vendor_areas?: string[]
        }
        Relationships: [
          {
            foreignKeyName: "delivery_price_shadow_log_checkout_group_id_fkey"
            columns: ["checkout_group_id"]
            isOneToOne: false
            referencedRelation: "checkout_groups"
            referencedColumns: ["id"]
          },
        ]
      }
      delivery_zones: {
        Row: {
          active: boolean
          created_at: string
          fee_ngwee: number
          label: string
          updated_at: string
          zone_key: string
        }
        Insert: {
          active?: boolean
          created_at?: string
          fee_ngwee: number
          label: string
          updated_at?: string
          zone_key: string
        }
        Update: {
          active?: boolean
          created_at?: string
          fee_ngwee?: number
          label?: string
          updated_at?: string
          zone_key?: string
        }
        Relationships: []
      }
      device_tokens: {
        Row: {
          app_version: string | null
          created_at: string
          id: string
          last_seen_at: string
          platform: string
          revoked_at: string | null
          token: string
          user_id: string
          vendor_id: string
        }
        Insert: {
          app_version?: string | null
          created_at?: string
          id?: string
          last_seen_at?: string
          platform: string
          revoked_at?: string | null
          token: string
          user_id: string
          vendor_id: string
        }
        Update: {
          app_version?: string | null
          created_at?: string
          id?: string
          last_seen_at?: string
          platform?: string
          revoked_at?: string | null
          token?: string
          user_id?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "device_tokens_user_id_fkey"
            columns: ["user_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "device_tokens_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "device_tokens_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      dispatch_handover_codes: {
        Row: {
          code: string
          created_at: string
          dispatch_request_id: string
          failed_attempts: number
          locked_until: string | null
          updated_at: string
          verified_at: string | null
        }
        Insert: {
          code: string
          created_at?: string
          dispatch_request_id: string
          failed_attempts?: number
          locked_until?: string | null
          updated_at?: string
          verified_at?: string | null
        }
        Update: {
          code?: string
          created_at?: string
          dispatch_request_id?: string
          failed_attempts?: number
          locked_until?: string | null
          updated_at?: string
          verified_at?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "dispatch_handover_codes_dispatch_request_id_fkey"
            columns: ["dispatch_request_id"]
            isOneToOne: true
            referencedRelation: "dispatch_requests"
            referencedColumns: ["id"]
          },
        ]
      }
      dispatch_request_events: {
        Row: {
          actor: string | null
          created_at: string
          dispatch_request_id: string
          from_status: string | null
          id: string
          note: string | null
          to_status: string
        }
        Insert: {
          actor?: string | null
          created_at?: string
          dispatch_request_id: string
          from_status?: string | null
          id?: string
          note?: string | null
          to_status: string
        }
        Update: {
          actor?: string | null
          created_at?: string
          dispatch_request_id?: string
          from_status?: string | null
          id?: string
          note?: string | null
          to_status?: string
        }
        Relationships: [
          {
            foreignKeyName: "dispatch_request_events_dispatch_request_id_fkey"
            columns: ["dispatch_request_id"]
            isOneToOne: false
            referencedRelation: "dispatch_requests"
            referencedColumns: ["id"]
          },
        ]
      }
      dispatch_requests: {
        Row: {
          accepted_at: string | null
          actual_cost_ngwee: number | null
          attempt_no: number
          cancelled_at: string | null
          cod_amount_ngwee: number
          cod_collected_at: string | null
          cod_collected_method: string | null
          cod_collected_ngwee: number | null
          cost_recorded_at: string | null
          cost_recorded_by: string | null
          courier_partner_id: string
          courier_reference: string | null
          created_at: string
          created_by: string | null
          delivered_at: string | null
          delivered_via: string | null
          direction: string
          failed_at: string | null
          failure_code: string | null
          failure_reason: string | null
          id: string
          last_notified_at: string | null
          notify_count: number
          order_id: string
          picked_up_at: string | null
          pickup_location_id: string | null
          pod_photo_public_id: string | null
          quoted_price_ngwee: number | null
          remittance_id: string | null
          requested_at: string
          status: string
          updated_at: string
        }
        Insert: {
          accepted_at?: string | null
          actual_cost_ngwee?: number | null
          attempt_no?: number
          cancelled_at?: string | null
          cod_amount_ngwee?: number
          cod_collected_at?: string | null
          cod_collected_method?: string | null
          cod_collected_ngwee?: number | null
          cost_recorded_at?: string | null
          cost_recorded_by?: string | null
          courier_partner_id: string
          courier_reference?: string | null
          created_at?: string
          created_by?: string | null
          delivered_at?: string | null
          delivered_via?: string | null
          direction?: string
          failed_at?: string | null
          failure_code?: string | null
          failure_reason?: string | null
          id?: string
          last_notified_at?: string | null
          notify_count?: number
          order_id: string
          picked_up_at?: string | null
          pickup_location_id?: string | null
          pod_photo_public_id?: string | null
          quoted_price_ngwee?: number | null
          remittance_id?: string | null
          requested_at?: string
          status?: string
          updated_at?: string
        }
        Update: {
          accepted_at?: string | null
          actual_cost_ngwee?: number | null
          attempt_no?: number
          cancelled_at?: string | null
          cod_amount_ngwee?: number
          cod_collected_at?: string | null
          cod_collected_method?: string | null
          cod_collected_ngwee?: number | null
          cost_recorded_at?: string | null
          cost_recorded_by?: string | null
          courier_partner_id?: string
          courier_reference?: string | null
          created_at?: string
          created_by?: string | null
          delivered_at?: string | null
          delivered_via?: string | null
          direction?: string
          failed_at?: string | null
          failure_code?: string | null
          failure_reason?: string | null
          id?: string
          last_notified_at?: string | null
          notify_count?: number
          order_id?: string
          picked_up_at?: string | null
          pickup_location_id?: string | null
          pod_photo_public_id?: string | null
          quoted_price_ngwee?: number | null
          remittance_id?: string | null
          requested_at?: string
          status?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "dispatch_requests_courier_partner_id_fkey"
            columns: ["courier_partner_id"]
            isOneToOne: false
            referencedRelation: "courier_partners"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "dispatch_requests_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "dispatch_requests_pickup_location_id_fkey"
            columns: ["pickup_location_id"]
            isOneToOne: false
            referencedRelation: "vendor_locations"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "dispatch_requests_remittance_id_fkey"
            columns: ["remittance_id"]
            isOneToOne: false
            referencedRelation: "courier_remittances"
            referencedColumns: ["id"]
          },
        ]
      }
      disputes: {
        Row: {
          admin_decision: string | null
          created_at: string
          event_id: string | null
          evidence_paths: string[]
          id: string
          kind: string
          opener_user_id: string
          order_id: string
          organiser_respond_by: string | null
          status: string
          updated_at: string
          vendor_response: string | null
        }
        Insert: {
          admin_decision?: string | null
          created_at?: string
          event_id?: string | null
          evidence_paths?: string[]
          id?: string
          kind?: string
          opener_user_id: string
          order_id: string
          organiser_respond_by?: string | null
          status?: string
          updated_at?: string
          vendor_response?: string | null
        }
        Update: {
          admin_decision?: string | null
          created_at?: string
          event_id?: string | null
          evidence_paths?: string[]
          id?: string
          kind?: string
          opener_user_id?: string
          order_id?: string
          organiser_respond_by?: string | null
          status?: string
          updated_at?: string
          vendor_response?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "disputes_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "disputes_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
        ]
      }
      door_payment_attempts: {
        Row: {
          amount_ngwee: number
          completed_at: string | null
          created_at: string
          dispatch_request_id: string
          failure_reason: string | null
          id: string
          initiated_by: string | null
          initiated_role: string
          lenco_reference: string
          observation_source: string | null
          observed_amount_ngwee: number | null
          operator: string
          order_id: string
          phone_e164: string
          provider_reference: string | null
          status: string
          updated_at: string
        }
        Insert: {
          amount_ngwee: number
          completed_at?: string | null
          created_at?: string
          dispatch_request_id: string
          failure_reason?: string | null
          id?: string
          initiated_by?: string | null
          initiated_role: string
          lenco_reference: string
          observation_source?: string | null
          observed_amount_ngwee?: number | null
          operator: string
          order_id: string
          phone_e164: string
          provider_reference?: string | null
          status?: string
          updated_at?: string
        }
        Update: {
          amount_ngwee?: number
          completed_at?: string | null
          created_at?: string
          dispatch_request_id?: string
          failure_reason?: string | null
          id?: string
          initiated_by?: string | null
          initiated_role?: string
          lenco_reference?: string
          observation_source?: string | null
          observed_amount_ngwee?: number | null
          operator?: string
          order_id?: string
          phone_e164?: string
          provider_reference?: string | null
          status?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "door_payment_attempts_dispatch_request_id_fkey"
            columns: ["dispatch_request_id"]
            isOneToOne: false
            referencedRelation: "door_payment_sessions"
            referencedColumns: ["dispatch_request_id"]
          },
          {
            foreignKeyName: "door_payment_attempts_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
        ]
      }
      door_payment_exceptions: {
        Row: {
          attempt_id: string
          created_at: string
          expected_amount_ngwee: number
          id: string
          ledger_transaction_id: string | null
          observed_amount_ngwee: number | null
          order_id: string
          reason: string
          resolution_note: string | null
          resolved_at: string | null
          resolved_by: string | null
          status: string
        }
        Insert: {
          attempt_id: string
          created_at?: string
          expected_amount_ngwee: number
          id?: string
          ledger_transaction_id?: string | null
          observed_amount_ngwee?: number | null
          order_id: string
          reason: string
          resolution_note?: string | null
          resolved_at?: string | null
          resolved_by?: string | null
          status?: string
        }
        Update: {
          attempt_id?: string
          created_at?: string
          expected_amount_ngwee?: number
          id?: string
          ledger_transaction_id?: string | null
          observed_amount_ngwee?: number | null
          order_id?: string
          reason?: string
          resolution_note?: string | null
          resolved_at?: string | null
          resolved_by?: string | null
          status?: string
        }
        Relationships: [
          {
            foreignKeyName: "door_payment_exceptions_attempt_id_fkey"
            columns: ["attempt_id"]
            isOneToOne: true
            referencedRelation: "door_payment_attempts"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "door_payment_exceptions_ledger_transaction_id_fkey"
            columns: ["ledger_transaction_id"]
            isOneToOne: false
            referencedRelation: "ledger_transactions"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "door_payment_exceptions_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
        ]
      }
      door_payment_sessions: {
        Row: {
          amount_ngwee: number
          arrived_at: string | null
          arrived_by: string | null
          created_at: string
          dispatch_request_id: string
          order_id: string
          settled_at: string | null
          settled_attempt_id: string | null
          settled_by: string | null
          settled_via: string | null
          updated_at: string
        }
        Insert: {
          amount_ngwee: number
          arrived_at?: string | null
          arrived_by?: string | null
          created_at?: string
          dispatch_request_id: string
          order_id: string
          settled_at?: string | null
          settled_attempt_id?: string | null
          settled_by?: string | null
          settled_via?: string | null
          updated_at?: string
        }
        Update: {
          amount_ngwee?: number
          arrived_at?: string | null
          arrived_by?: string | null
          created_at?: string
          dispatch_request_id?: string
          order_id?: string
          settled_at?: string | null
          settled_attempt_id?: string | null
          settled_by?: string | null
          settled_via?: string | null
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "door_payment_sessions_dispatch_request_id_fkey"
            columns: ["dispatch_request_id"]
            isOneToOne: true
            referencedRelation: "dispatch_requests"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "door_payment_sessions_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
        ]
      }
      embedding_jobs: {
        Row: {
          attempts: number
          batch_cost_usd: number | null
          created_at: string
          entity_id: string
          entity_kind: string
          id: string
          last_error: string | null
          processed_at: string | null
          search_document_id: string
          status: string
          updated_at: string
        }
        Insert: {
          attempts?: number
          batch_cost_usd?: number | null
          created_at?: string
          entity_id: string
          entity_kind: string
          id?: string
          last_error?: string | null
          processed_at?: string | null
          search_document_id: string
          status?: string
          updated_at?: string
        }
        Update: {
          attempts?: number
          batch_cost_usd?: number | null
          created_at?: string
          entity_id?: string
          entity_kind?: string
          id?: string
          last_error?: string | null
          processed_at?: string | null
          search_document_id?: string
          status?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "embedding_jobs_search_document_id_fkey"
            columns: ["search_document_id"]
            isOneToOne: false
            referencedRelation: "search_documents"
            referencedColumns: ["id"]
          },
        ]
      }
      enquiry_messages: {
        Row: {
          body: string
          created_at: string
          id: string
          sender_id: string
          sender_role: string
          thread_id: string
        }
        Insert: {
          body: string
          created_at?: string
          id?: string
          sender_id: string
          sender_role: string
          thread_id: string
        }
        Update: {
          body?: string
          created_at?: string
          id?: string
          sender_id?: string
          sender_role?: string
          thread_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "enquiry_messages_thread_id_fkey"
            columns: ["thread_id"]
            isOneToOne: false
            referencedRelation: "enquiry_threads"
            referencedColumns: ["id"]
          },
        ]
      }
      enquiry_threads: {
        Row: {
          created_at: string
          customer_id: string
          id: string
          last_message_at: string | null
          status: string
          subject_id: string
          subject_kind: string
          updated_at: string
          vendor_id: string
        }
        Insert: {
          created_at?: string
          customer_id: string
          id?: string
          last_message_at?: string | null
          status?: string
          subject_id: string
          subject_kind: string
          updated_at?: string
          vendor_id: string
        }
        Update: {
          created_at?: string
          customer_id?: string
          id?: string
          last_message_at?: string | null
          status?: string
          subject_id?: string
          subject_kind?: string
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "enquiry_threads_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "enquiry_threads_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      event_access_credentials: {
        Row: {
          code_hash: string
          created_at: string
          event_id: string
          rotated_at: string
          version: number
        }
        Insert: {
          code_hash: string
          created_at?: string
          event_id: string
          rotated_at?: string
          version?: number
        }
        Update: {
          code_hash?: string
          created_at?: string
          event_id?: string
          rotated_at?: string
          version?: number
        }
        Relationships: [
          {
            foreignKeyName: "event_access_credentials_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: true
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
        ]
      }
      event_affiliates: {
        Row: {
          active: boolean
          code: string
          commission_bps: number
          created_at: string
          event_id: string
          id: string
          updated_at: string
          user_id: string | null
        }
        Insert: {
          active?: boolean
          code: string
          commission_bps?: number
          created_at?: string
          event_id: string
          id?: string
          updated_at?: string
          user_id?: string | null
        }
        Update: {
          active?: boolean
          code?: string
          commission_bps?: number
          created_at?: string
          event_id?: string
          id?: string
          updated_at?: string
          user_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "event_affiliates_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
        ]
      }
      event_campaigns: {
        Row: {
          audience: string
          channel: string
          created_at: string
          created_by: string
          event_id: string
          id: string
          name: string
          scheduled_at: string | null
          status: string
          updated_at: string
        }
        Insert: {
          audience: string
          channel: string
          created_at?: string
          created_by: string
          event_id: string
          id?: string
          name: string
          scheduled_at?: string | null
          status?: string
          updated_at?: string
        }
        Update: {
          audience?: string
          channel?: string
          created_at?: string
          created_by?: string
          event_id?: string
          id?: string
          name?: string
          scheduled_at?: string | null
          status?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "event_campaigns_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
        ]
      }
      event_categories: {
        Row: {
          created_at: string
          icon: string | null
          image_alt: string | null
          image_public_id: string | null
          label_key: string
          name: string | null
          parent_slug: string | null
          show_in_customer: boolean
          show_in_vendor: boolean
          slug: string
          sort: number
          status: Database["public"]["Enums"]["taxonomy_status"]
          updated_at: string
          updated_by: string | null
        }
        Insert: {
          created_at?: string
          icon?: string | null
          image_alt?: string | null
          image_public_id?: string | null
          label_key: string
          name?: string | null
          parent_slug?: string | null
          show_in_customer?: boolean
          show_in_vendor?: boolean
          slug: string
          sort?: number
          status?: Database["public"]["Enums"]["taxonomy_status"]
          updated_at?: string
          updated_by?: string | null
        }
        Update: {
          created_at?: string
          icon?: string | null
          image_alt?: string | null
          image_public_id?: string | null
          label_key?: string
          name?: string | null
          parent_slug?: string | null
          show_in_customer?: boolean
          show_in_vendor?: boolean
          slug?: string
          sort?: number
          status?: Database["public"]["Enums"]["taxonomy_status"]
          updated_at?: string
          updated_by?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "event_categories_parent_slug_fkey"
            columns: ["parent_slug"]
            isOneToOne: false
            referencedRelation: "event_categories"
            referencedColumns: ["slug"]
          },
        ]
      }
      event_checkin_overrides: {
        Row: {
          actor_user_id: string
          created_at: string
          event_id: string
          id: string
          instance_id: string
          reason: string
          ticket_id: string
        }
        Insert: {
          actor_user_id: string
          created_at?: string
          event_id: string
          id?: string
          instance_id: string
          reason: string
          ticket_id: string
        }
        Update: {
          actor_user_id?: string
          created_at?: string
          event_id?: string
          id?: string
          instance_id?: string
          reason?: string
          ticket_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "event_checkin_overrides_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_checkin_overrides_instance_id_fkey"
            columns: ["instance_id"]
            isOneToOne: false
            referencedRelation: "event_instances"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_checkin_overrides_ticket_id_fkey"
            columns: ["ticket_id"]
            isOneToOne: false
            referencedRelation: "tickets"
            referencedColumns: ["id"]
          },
        ]
      }
      event_collab_audit: {
        Row: {
          action: string
          actor_role: string
          actor_user_id: string | null
          created_at: string
          from_status: string | null
          id: number
          reason: string | null
          request_id: string
          to_status: string
        }
        Insert: {
          action: string
          actor_role: string
          actor_user_id?: string | null
          created_at?: string
          from_status?: string | null
          id?: never
          reason?: string | null
          request_id: string
          to_status: string
        }
        Update: {
          action?: string
          actor_role?: string
          actor_user_id?: string | null
          created_at?: string
          from_status?: string | null
          id?: never
          reason?: string | null
          request_id?: string
          to_status?: string
        }
        Relationships: [
          {
            foreignKeyName: "event_collab_audit_request_id_fkey"
            columns: ["request_id"]
            isOneToOne: false
            referencedRelation: "event_collab_requests"
            referencedColumns: ["id"]
          },
        ]
      }
      event_collab_organiser_prefs: {
        Row: {
          accepts_requests: boolean
          blurb: string | null
          created_at: string
          updated_at: string
          vendor_id: string
        }
        Insert: {
          accepts_requests?: boolean
          blurb?: string | null
          created_at?: string
          updated_at?: string
          vendor_id: string
        }
        Update: {
          accepts_requests?: boolean
          blurb?: string | null
          created_at?: string
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "event_collab_organiser_prefs_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: true
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "event_collab_organiser_prefs_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: true
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      event_collab_requests: {
        Row: {
          checklist: Json
          created_at: string
          decided_at: string | null
          event_draft: Json
          event_id: string | null
          id: string
          organiser_note: string | null
          organiser_vendor_id: string
          proposer_vendor_id: string
          published_at: string | null
          readiness_pct: number
          revenue_share_bps: number | null
          status: string
          submitted_at: string | null
          updated_at: string
        }
        Insert: {
          checklist?: Json
          created_at?: string
          decided_at?: string | null
          event_draft?: Json
          event_id?: string | null
          id?: string
          organiser_note?: string | null
          organiser_vendor_id: string
          proposer_vendor_id: string
          published_at?: string | null
          readiness_pct?: number
          revenue_share_bps?: number | null
          status?: string
          submitted_at?: string | null
          updated_at?: string
        }
        Update: {
          checklist?: Json
          created_at?: string
          decided_at?: string | null
          event_draft?: Json
          event_id?: string | null
          id?: string
          organiser_note?: string | null
          organiser_vendor_id?: string
          proposer_vendor_id?: string
          published_at?: string | null
          readiness_pct?: number
          revenue_share_bps?: number | null
          status?: string
          submitted_at?: string | null
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "event_collab_requests_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_collab_requests_organiser_vendor_id_fkey"
            columns: ["organiser_vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "event_collab_requests_organiser_vendor_id_fkey"
            columns: ["organiser_vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_collab_requests_proposer_vendor_id_fkey"
            columns: ["proposer_vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "event_collab_requests_proposer_vendor_id_fkey"
            columns: ["proposer_vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      event_gmv_reservations: {
        Row: {
          amount_ngwee: number
          captured_at: string | null
          checkout_group_id: string
          created_at: string
          event_id: string
          expires_at: string
          organiser_vendor_id: string
          released_at: string | null
          status: string
          updated_at: string
        }
        Insert: {
          amount_ngwee: number
          captured_at?: string | null
          checkout_group_id: string
          created_at?: string
          event_id: string
          expires_at: string
          organiser_vendor_id: string
          released_at?: string | null
          status?: string
          updated_at?: string
        }
        Update: {
          amount_ngwee?: number
          captured_at?: string | null
          checkout_group_id?: string
          created_at?: string
          event_id?: string
          expires_at?: string
          organiser_vendor_id?: string
          released_at?: string | null
          status?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "event_gmv_reservations_checkout_group_id_fkey"
            columns: ["checkout_group_id"]
            isOneToOne: true
            referencedRelation: "checkout_groups"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_gmv_reservations_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_gmv_reservations_organiser_vendor_id_fkey"
            columns: ["organiser_vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "event_gmv_reservations_organiser_vendor_id_fkey"
            columns: ["organiser_vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      event_instances: {
        Row: {
          capacity: number
          created_at: string
          ends_at: string
          event_id: string
          id: string
          recurrence_key: string | null
          starts_at: string
          status: string
          updated_at: string
        }
        Insert: {
          capacity: number
          created_at?: string
          ends_at: string
          event_id: string
          id?: string
          recurrence_key?: string | null
          starts_at: string
          status?: string
          updated_at?: string
        }
        Update: {
          capacity?: number
          created_at?: string
          ends_at?: string
          event_id?: string
          id?: string
          recurrence_key?: string | null
          starts_at?: string
          status?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "event_instances_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
        ]
      }
      event_promo_codes: {
        Row: {
          active: boolean
          code: string
          created_at: string
          discount_kind: string
          discount_value: number
          ends_at: string | null
          event_id: string
          id: string
          max_redemptions: number | null
          starts_at: string | null
          updated_at: string
        }
        Insert: {
          active?: boolean
          code: string
          created_at?: string
          discount_kind: string
          discount_value: number
          ends_at?: string | null
          event_id: string
          id?: string
          max_redemptions?: number | null
          starts_at?: string | null
          updated_at?: string
        }
        Update: {
          active?: boolean
          code?: string
          created_at?: string
          discount_kind?: string
          discount_value?: number
          ends_at?: string | null
          event_id?: string
          id?: string
          max_redemptions?: number | null
          starts_at?: string | null
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "event_promo_codes_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
        ]
      }
      event_promo_redemptions: {
        Row: {
          created_at: string
          customer_id: string
          discount_ngwee: number
          event_id: string
          id: string
          order_id: string
          promo_id: string
        }
        Insert: {
          created_at?: string
          customer_id: string
          discount_ngwee: number
          event_id: string
          id?: string
          order_id: string
          promo_id: string
        }
        Update: {
          created_at?: string
          customer_id?: string
          discount_ngwee?: number
          event_id?: string
          id?: string
          order_id?: string
          promo_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "event_promo_redemptions_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_promo_redemptions_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: true
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_promo_redemptions_promo_id_fkey"
            columns: ["promo_id"]
            isOneToOne: false
            referencedRelation: "event_promo_codes"
            referencedColumns: ["id"]
          },
        ]
      }
      event_refund_jobs: {
        Row: {
          amount_ngwee: number
          attempts: number
          created_at: string
          customer_id: string
          event_id: string
          id: string
          last_error: string | null
          locked_at: string | null
          next_retry_at: string | null
          order_id: string
          payout_id: string | null
          policy_snapshot: Json
          refund_id: string | null
          source: string
          source_key: string
          status: string
          updated_at: string
        }
        Insert: {
          amount_ngwee: number
          attempts?: number
          created_at?: string
          customer_id: string
          event_id: string
          id?: string
          last_error?: string | null
          locked_at?: string | null
          next_retry_at?: string | null
          order_id: string
          payout_id?: string | null
          policy_snapshot: Json
          refund_id?: string | null
          source: string
          source_key: string
          status?: string
          updated_at?: string
        }
        Update: {
          amount_ngwee?: number
          attempts?: number
          created_at?: string
          customer_id?: string
          event_id?: string
          id?: string
          last_error?: string | null
          locked_at?: string | null
          next_retry_at?: string | null
          order_id?: string
          payout_id?: string | null
          policy_snapshot?: Json
          refund_id?: string | null
          source?: string
          source_key?: string
          status?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "event_refund_jobs_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_refund_jobs_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_refund_jobs_payout_id_fkey"
            columns: ["payout_id"]
            isOneToOne: false
            referencedRelation: "payouts"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_refund_jobs_refund_id_fkey"
            columns: ["refund_id"]
            isOneToOne: false
            referencedRelation: "refunds"
            referencedColumns: ["id"]
          },
        ]
      }
      event_reschedules: {
        Row: {
          actor_user_id: string
          announced_at: string
          created_at: string
          event_id: string
          id: string
          new_schedule: Json
          new_venue: string | null
          old_schedule: Json
          old_venue: string | null
          opt_out_deadline: string
          reason: string
        }
        Insert: {
          actor_user_id: string
          announced_at?: string
          created_at?: string
          event_id: string
          id?: string
          new_schedule: Json
          new_venue?: string | null
          old_schedule: Json
          old_venue?: string | null
          opt_out_deadline: string
          reason: string
        }
        Update: {
          actor_user_id?: string
          announced_at?: string
          created_at?: string
          event_id?: string
          id?: string
          new_schedule?: Json
          new_venue?: string | null
          old_schedule?: Json
          old_venue?: string | null
          opt_out_deadline?: string
          reason?: string
        }
        Relationships: [
          {
            foreignKeyName: "event_reschedules_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
        ]
      }
      event_revenue_splits: {
        Row: {
          co_host_share_bps: number
          co_host_vendor_id: string
          collaboration_request_id: string
          created_at: string
          event_id: string
          organiser_vendor_id: string
        }
        Insert: {
          co_host_share_bps: number
          co_host_vendor_id: string
          collaboration_request_id: string
          created_at?: string
          event_id: string
          organiser_vendor_id: string
        }
        Update: {
          co_host_share_bps?: number
          co_host_vendor_id?: string
          collaboration_request_id?: string
          created_at?: string
          event_id?: string
          organiser_vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "event_revenue_splits_co_host_vendor_id_fkey"
            columns: ["co_host_vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "event_revenue_splits_co_host_vendor_id_fkey"
            columns: ["co_host_vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_revenue_splits_collaboration_request_id_fkey"
            columns: ["collaboration_request_id"]
            isOneToOne: true
            referencedRelation: "event_collab_requests"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_revenue_splits_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: true
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_revenue_splits_organiser_vendor_id_fkey"
            columns: ["organiser_vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "event_revenue_splits_organiser_vendor_id_fkey"
            columns: ["organiser_vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      event_rsvps: {
        Row: {
          created_at: string
          event_id: string
          instance_id: string
          order_id: string | null
          qty: number
          ticket_type_id: string
          user_id: string
        }
        Insert: {
          created_at?: string
          event_id: string
          instance_id: string
          order_id?: string | null
          qty: number
          ticket_type_id: string
          user_id: string
        }
        Update: {
          created_at?: string
          event_id?: string
          instance_id?: string
          order_id?: string | null
          qty?: number
          ticket_type_id?: string
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "event_rsvps_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_rsvps_instance_id_fkey"
            columns: ["instance_id"]
            isOneToOne: false
            referencedRelation: "event_instances"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_rsvps_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_rsvps_ticket_type_id_fkey"
            columns: ["ticket_type_id"]
            isOneToOne: false
            referencedRelation: "ticket_types"
            referencedColumns: ["id"]
          },
        ]
      }
      event_settlement_snapshots: {
        Row: {
          created_at: string
          event_id: string
          held_by_reschedule_id: string | null
          instance_id: string
          order_id: string
          schedule: Json
          status: string
          updated_at: string
        }
        Insert: {
          created_at?: string
          event_id: string
          held_by_reschedule_id?: string | null
          instance_id: string
          order_id: string
          schedule: Json
          status?: string
          updated_at?: string
        }
        Update: {
          created_at?: string
          event_id?: string
          held_by_reschedule_id?: string | null
          instance_id?: string
          order_id?: string
          schedule?: Json
          status?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "event_settlement_snapshots_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_settlement_snapshots_held_by_reschedule_id_fkey"
            columns: ["held_by_reschedule_id"]
            isOneToOne: false
            referencedRelation: "event_reschedules"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_settlement_snapshots_instance_id_fkey"
            columns: ["instance_id"]
            isOneToOne: false
            referencedRelation: "event_instances"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "event_settlement_snapshots_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: true
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
        ]
      }
      event_team_invites: {
        Row: {
          accepted_at: string | null
          accepted_by: string | null
          created_at: string
          event_id: string
          expires_at: string
          id: string
          invited_by: string
          invitee_phone: string
          revoked_at: string | null
          role: string
          status: string
          token_digest: string
          updated_at: string
        }
        Insert: {
          accepted_at?: string | null
          accepted_by?: string | null
          created_at?: string
          event_id: string
          expires_at: string
          id?: string
          invited_by: string
          invitee_phone: string
          revoked_at?: string | null
          role: string
          status?: string
          token_digest: string
          updated_at?: string
        }
        Update: {
          accepted_at?: string | null
          accepted_by?: string | null
          created_at?: string
          event_id?: string
          expires_at?: string
          id?: string
          invited_by?: string
          invitee_phone?: string
          revoked_at?: string | null
          role?: string
          status?: string
          token_digest?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "event_team_invites_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
        ]
      }
      event_team_members: {
        Row: {
          accepted_at: string
          created_at: string
          event_id: string
          id: string
          invited_by: string | null
          revoked_at: string | null
          role: string
          updated_at: string
          user_id: string
        }
        Insert: {
          accepted_at?: string
          created_at?: string
          event_id: string
          id?: string
          invited_by?: string | null
          revoked_at?: string | null
          role: string
          updated_at?: string
          user_id: string
        }
        Update: {
          accepted_at?: string
          created_at?: string
          event_id?: string
          id?: string
          invited_by?: string | null
          revoked_at?: string | null
          role?: string
          updated_at?: string
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "event_team_members_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
        ]
      }
      events: {
        Row: {
          access_code_hash: string | null
          age_restriction: number | null
          archetype: string | null
          archetype_details: Json
          cancellation_reason: string | null
          cancelled_at: string | null
          cancelled_by: string | null
          category_slug: string | null
          city: string | null
          created_at: string
          description: string | null
          event_type: string
          high_value_verified_at: string | null
          high_value_verified_by: string | null
          id: string
          id_check_enabled: boolean
          images: string[]
          landmark: string | null
          lat: number | null
          lng: number | null
          organiser_vendor_id: string
          platform_fee_payer: string
          recurrence_horizon_days: number
          recurrence_rule: string | null
          recurrence_timezone: string | null
          recurrence_until: string | null
          refund_policy_key: string | null
          slug: string
          sponsor_review_pending: boolean
          status: string
          terms: string | null
          title: string
          updated_at: string
          venue: string | null
          visibility: string
        }
        Insert: {
          access_code_hash?: string | null
          age_restriction?: number | null
          archetype?: string | null
          archetype_details?: Json
          cancellation_reason?: string | null
          cancelled_at?: string | null
          cancelled_by?: string | null
          category_slug?: string | null
          city?: string | null
          created_at?: string
          description?: string | null
          event_type?: string
          high_value_verified_at?: string | null
          high_value_verified_by?: string | null
          id?: string
          id_check_enabled?: boolean
          images?: string[]
          landmark?: string | null
          lat?: number | null
          lng?: number | null
          organiser_vendor_id: string
          platform_fee_payer?: string
          recurrence_horizon_days?: number
          recurrence_rule?: string | null
          recurrence_timezone?: string | null
          recurrence_until?: string | null
          refund_policy_key?: string | null
          slug: string
          sponsor_review_pending?: boolean
          status?: string
          terms?: string | null
          title: string
          updated_at?: string
          venue?: string | null
          visibility?: string
        }
        Update: {
          access_code_hash?: string | null
          age_restriction?: number | null
          archetype?: string | null
          archetype_details?: Json
          cancellation_reason?: string | null
          cancelled_at?: string | null
          cancelled_by?: string | null
          category_slug?: string | null
          city?: string | null
          created_at?: string
          description?: string | null
          event_type?: string
          high_value_verified_at?: string | null
          high_value_verified_by?: string | null
          id?: string
          id_check_enabled?: boolean
          images?: string[]
          landmark?: string | null
          lat?: number | null
          lng?: number | null
          organiser_vendor_id?: string
          platform_fee_payer?: string
          recurrence_horizon_days?: number
          recurrence_rule?: string | null
          recurrence_timezone?: string | null
          recurrence_until?: string | null
          refund_policy_key?: string | null
          slug?: string
          sponsor_review_pending?: boolean
          status?: string
          terms?: string | null
          title?: string
          updated_at?: string
          venue?: string | null
          visibility?: string
        }
        Relationships: [
          {
            foreignKeyName: "events_category_slug_fkey"
            columns: ["category_slug"]
            isOneToOne: false
            referencedRelation: "event_categories"
            referencedColumns: ["slug"]
          },
          {
            foreignKeyName: "events_organiser_vendor_id_fkey"
            columns: ["organiser_vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "events_organiser_vendor_id_fkey"
            columns: ["organiser_vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      feature_flags: {
        Row: {
          created_at: string
          description: string | null
          enabled: boolean
          flag: string
          updated_at: string
        }
        Insert: {
          created_at?: string
          description?: string | null
          enabled?: boolean
          flag: string
          updated_at?: string
        }
        Update: {
          created_at?: string
          description?: string | null
          enabled?: boolean
          flag?: string
          updated_at?: string
        }
        Relationships: []
      }
      flags: {
        Row: {
          created_at: string
          entity_id: string
          entity_type: string
          id: string
          reason: string
          reporter_user_id: string
          status: string
          updated_at: string
        }
        Insert: {
          created_at?: string
          entity_id: string
          entity_type: string
          id?: string
          reason: string
          reporter_user_id: string
          status?: string
          updated_at?: string
        }
        Update: {
          created_at?: string
          entity_id?: string
          entity_type?: string
          id?: string
          reason?: string
          reporter_user_id?: string
          status?: string
          updated_at?: string
        }
        Relationships: []
      }
      flash_deals: {
        Row: {
          created_at: string
          created_by: string | null
          deal_price_ngwee: number
          enabled: boolean
          ends_at: string
          id: string
          listing_id: string
          position: number
          reference_price_ngwee: number
          starts_at: string
          updated_at: string
          updated_by: string | null
        }
        Insert: {
          created_at?: string
          created_by?: string | null
          deal_price_ngwee: number
          enabled?: boolean
          ends_at: string
          id?: string
          listing_id: string
          position?: number
          reference_price_ngwee: number
          starts_at: string
          updated_at?: string
          updated_by?: string | null
        }
        Update: {
          created_at?: string
          created_by?: string | null
          deal_price_ngwee?: number
          enabled?: boolean
          ends_at?: string
          id?: string
          listing_id?: string
          position?: number
          reference_price_ngwee?: number
          starts_at?: string
          updated_at?: string
          updated_by?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "flash_deals_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
        ]
      }
      funnel_events: {
        Row: {
          checkout_group_id: string | null
          created_at: string
          customer_id: string | null
          id: string
          snapshot: Json
          stage: string
        }
        Insert: {
          checkout_group_id?: string | null
          created_at?: string
          customer_id?: string | null
          id?: string
          snapshot?: Json
          stage: string
        }
        Update: {
          checkout_group_id?: string | null
          created_at?: string
          customer_id?: string | null
          id?: string
          snapshot?: Json
          stage?: string
        }
        Relationships: [
          {
            foreignKeyName: "funnel_events_checkout_group_id_fkey"
            columns: ["checkout_group_id"]
            isOneToOne: false
            referencedRelation: "checkout_groups"
            referencedColumns: ["id"]
          },
        ]
      }
      fx_rates: {
        Row: {
          base_currency: string
          created_at: string
          created_by: string | null
          effective_at: string
          expires_at: string
          id: string
          quote_currency: string
          rate_zmw_per_usd_micros: number
          source: string
          source_reference: string | null
          superseded_at: string | null
          vendor_margin_bps: number
        }
        Insert: {
          base_currency?: string
          created_at?: string
          created_by?: string | null
          effective_at: string
          expires_at: string
          id?: string
          quote_currency?: string
          rate_zmw_per_usd_micros: number
          source: string
          source_reference?: string | null
          superseded_at?: string | null
          vendor_margin_bps?: number
        }
        Update: {
          base_currency?: string
          created_at?: string
          created_by?: string | null
          effective_at?: string
          expires_at?: string
          id?: string
          quote_currency?: string
          rate_zmw_per_usd_micros?: number
          source?: string
          source_reference?: string | null
          superseded_at?: string | null
          vendor_margin_bps?: number
        }
        Relationships: []
      }
      gift_details: {
        Row: {
          buyer_attested_at: string
          buyer_id: string
          checkout_group_id: string
          created_at: string
          message: string | null
          recipient_name: string
          recipient_notified_at: string | null
          recipient_opt_out_token_hash: string | null
          recipient_opted_out_at: string | null
          recipient_phone: string | null
          redacted_at: string | null
          updated_at: string
        }
        Insert: {
          buyer_attested_at: string
          buyer_id: string
          checkout_group_id: string
          created_at?: string
          message?: string | null
          recipient_name: string
          recipient_notified_at?: string | null
          recipient_opt_out_token_hash?: string | null
          recipient_opted_out_at?: string | null
          recipient_phone?: string | null
          redacted_at?: string | null
          updated_at?: string
        }
        Update: {
          buyer_attested_at?: string
          buyer_id?: string
          checkout_group_id?: string
          created_at?: string
          message?: string | null
          recipient_name?: string
          recipient_notified_at?: string | null
          recipient_opt_out_token_hash?: string | null
          recipient_opted_out_at?: string | null
          recipient_phone?: string | null
          redacted_at?: string | null
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "gift_details_checkout_group_id_fkey"
            columns: ["checkout_group_id"]
            isOneToOne: true
            referencedRelation: "checkout_groups"
            referencedColumns: ["id"]
          },
        ]
      }
      home_feed_sections: {
        Row: {
          audience: string
          config: Json
          created_at: string
          created_by: string | null
          enabled: boolean
          ends_at: string | null
          id: string
          key: string
          layout: string
          position: number
          section_type: string
          starts_at: string | null
          title_i18n: Json
          title_key: string | null
          updated_at: string
          updated_by: string | null
        }
        Insert: {
          audience?: string
          config?: Json
          created_at?: string
          created_by?: string | null
          enabled?: boolean
          ends_at?: string | null
          id?: string
          key: string
          layout?: string
          position?: number
          section_type: string
          starts_at?: string | null
          title_i18n?: Json
          title_key?: string | null
          updated_at?: string
          updated_by?: string | null
        }
        Update: {
          audience?: string
          config?: Json
          created_at?: string
          created_by?: string | null
          enabled?: boolean
          ends_at?: string | null
          id?: string
          key?: string
          layout?: string
          position?: number
          section_type?: string
          starts_at?: string | null
          title_i18n?: Json
          title_key?: string | null
          updated_at?: string
          updated_by?: string | null
        }
        Relationships: []
      }
      import_request_quotes: {
        Row: {
          clearing_ngwee: number
          created_at: string
          duty_ngwee: number
          freight_ngwee: number
          id: string
          is_estimate: boolean
          lead_time_days: number | null
          notes: string | null
          other_ngwee: number
          partner_label: string | null
          product_ngwee: number
          quoted_by: string | null
          request_id: string
          total_ngwee: number | null
          valid_until: string | null
        }
        Insert: {
          clearing_ngwee: number
          created_at?: string
          duty_ngwee: number
          freight_ngwee: number
          id?: string
          is_estimate?: boolean
          lead_time_days?: number | null
          notes?: string | null
          other_ngwee?: number
          partner_label?: string | null
          product_ngwee: number
          quoted_by?: string | null
          request_id: string
          total_ngwee?: number | null
          valid_until?: string | null
        }
        Update: {
          clearing_ngwee?: number
          created_at?: string
          duty_ngwee?: number
          freight_ngwee?: number
          id?: string
          is_estimate?: boolean
          lead_time_days?: number | null
          notes?: string | null
          other_ngwee?: number
          partner_label?: string | null
          product_ngwee?: number
          quoted_by?: string | null
          request_id?: string
          total_ngwee?: number | null
          valid_until?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "import_request_quotes_request_id_fkey"
            columns: ["request_id"]
            isOneToOne: false
            referencedRelation: "import_requests"
            referencedColumns: ["id"]
          },
        ]
      }
      import_requests: {
        Row: {
          created_at: string
          description: string | null
          destination_city: string | null
          id: string
          image_urls: string[]
          quantity: number
          reference_url: string | null
          requested_by: string | null
          status: string
          target_unit_price_ngwee: number | null
          title: string
          unit: string
          updated_at: string
          vendor_id: string
        }
        Insert: {
          created_at?: string
          description?: string | null
          destination_city?: string | null
          id?: string
          image_urls?: string[]
          quantity: number
          reference_url?: string | null
          requested_by?: string | null
          status?: string
          target_unit_price_ngwee?: number | null
          title: string
          unit?: string
          updated_at?: string
          vendor_id: string
        }
        Update: {
          created_at?: string
          description?: string | null
          destination_city?: string | null
          id?: string
          image_urls?: string[]
          quantity?: number
          reference_url?: string | null
          requested_by?: string | null
          status?: string
          target_unit_price_ngwee?: number | null
          title?: string
          unit?: string
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "import_requests_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "import_requests_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      in_app_notifications: {
        Row: {
          audience: string
          created_at: string
          dedupe_key: string
          i18n_key: string
          id: string
          link_path: string | null
          params: Json
          read_at: string | null
          recipient_user_id: string
          seen_at: string | null
          type: string
        }
        Insert: {
          audience: string
          created_at?: string
          dedupe_key: string
          i18n_key: string
          id?: string
          link_path?: string | null
          params?: Json
          read_at?: string | null
          recipient_user_id: string
          seen_at?: string | null
          type: string
        }
        Update: {
          audience?: string
          created_at?: string
          dedupe_key?: string
          i18n_key?: string
          id?: string
          link_path?: string | null
          params?: Json
          read_at?: string | null
          recipient_user_id?: string
          seen_at?: string | null
          type?: string
        }
        Relationships: []
      }
      intake_deep_links: {
        Row: {
          created_at: string
          expires_at: string
          id: string
          redeemed_at: string | null
          session_id: string
          token_hash: string
        }
        Insert: {
          created_at?: string
          expires_at: string
          id?: string
          redeemed_at?: string | null
          session_id: string
          token_hash: string
        }
        Update: {
          created_at?: string
          expires_at?: string
          id?: string
          redeemed_at?: string | null
          session_id?: string
          token_hash?: string
        }
        Relationships: [
          {
            foreignKeyName: "intake_deep_links_session_id_fkey"
            columns: ["session_id"]
            isOneToOne: false
            referencedRelation: "intake_sessions"
            referencedColumns: ["id"]
          },
        ]
      }
      intake_draft_fields: {
        Row: {
          category_id: string | null
          condition: string | null
          created_at: string
          description: string | null
          price_ngwee: number | null
          pricing_mode: string | null
          quantity: number | null
          sale_unit: string | null
          session_id: string
          specifications: Json
          stock_mode: string | null
          title: string | null
          updated_at: string
        }
        Insert: {
          category_id?: string | null
          condition?: string | null
          created_at?: string
          description?: string | null
          price_ngwee?: number | null
          pricing_mode?: string | null
          quantity?: number | null
          sale_unit?: string | null
          session_id: string
          specifications?: Json
          stock_mode?: string | null
          title?: string | null
          updated_at?: string
        }
        Update: {
          category_id?: string | null
          condition?: string | null
          created_at?: string
          description?: string | null
          price_ngwee?: number | null
          pricing_mode?: string | null
          quantity?: number | null
          sale_unit?: string | null
          session_id?: string
          specifications?: Json
          stock_mode?: string | null
          title?: string | null
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "intake_draft_fields_category_id_fkey"
            columns: ["category_id"]
            isOneToOne: false
            referencedRelation: "categories"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "intake_draft_fields_session_id_fkey"
            columns: ["session_id"]
            isOneToOne: true
            referencedRelation: "intake_sessions"
            referencedColumns: ["id"]
          },
        ]
      }
      intake_events: {
        Row: {
          detail: Json
          disposition: string | null
          from_status: string | null
          id: string
          kind: string
          message_kind: string | null
          occurred_at: string
          provider_event_id: string | null
          session_id: string | null
          to_status: string | null
          vendor_id: string | null
        }
        Insert: {
          detail?: Json
          disposition?: string | null
          from_status?: string | null
          id?: string
          kind: string
          message_kind?: string | null
          occurred_at?: string
          provider_event_id?: string | null
          session_id?: string | null
          to_status?: string | null
          vendor_id?: string | null
        }
        Update: {
          detail?: Json
          disposition?: string | null
          from_status?: string | null
          id?: string
          kind?: string
          message_kind?: string | null
          occurred_at?: string
          provider_event_id?: string | null
          session_id?: string | null
          to_status?: string | null
          vendor_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "intake_events_session_id_fkey"
            columns: ["session_id"]
            isOneToOne: false
            referencedRelation: "intake_sessions"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "intake_events_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "intake_events_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      intake_field_provenance: {
        Row: {
          confidence: number | null
          field_name: string
          model_ref: string | null
          recorded_at: string
          session_id: string
          source: string
        }
        Insert: {
          confidence?: number | null
          field_name: string
          model_ref?: string | null
          recorded_at?: string
          session_id: string
          source: string
        }
        Update: {
          confidence?: number | null
          field_name?: string
          model_ref?: string | null
          recorded_at?: string
          session_id?: string
          source?: string
        }
        Relationships: [
          {
            foreignKeyName: "intake_field_provenance_session_id_fkey"
            columns: ["session_id"]
            isOneToOne: false
            referencedRelation: "intake_sessions"
            referencedColumns: ["id"]
          },
        ]
      }
      intake_media: {
        Row: {
          byte_size: number
          content_hash: string
          fetched_at: string
          height_px: number | null
          id: string
          mime_type: string
          session_id: string
          storage_path: string
          width_px: number | null
        }
        Insert: {
          byte_size: number
          content_hash: string
          fetched_at?: string
          height_px?: number | null
          id?: string
          mime_type: string
          session_id: string
          storage_path: string
          width_px?: number | null
        }
        Update: {
          byte_size?: number
          content_hash?: string
          fetched_at?: string
          height_px?: number | null
          id?: string
          mime_type?: string
          session_id?: string
          storage_path?: string
          width_px?: number | null
        }
        Relationships: [
          {
            foreignKeyName: "intake_media_session_id_fkey"
            columns: ["session_id"]
            isOneToOne: false
            referencedRelation: "intake_sessions"
            referencedColumns: ["id"]
          },
        ]
      }
      intake_messages: {
        Row: {
          id: string
          kind: string
          provider_message_id: string
          purge_after: string
          raw_excerpt: string | null
          received_at: string
          session_id: string
        }
        Insert: {
          id?: string
          kind: string
          provider_message_id: string
          purge_after?: string
          raw_excerpt?: string | null
          received_at?: string
          session_id: string
        }
        Update: {
          id?: string
          kind?: string
          provider_message_id?: string
          purge_after?: string
          raw_excerpt?: string | null
          received_at?: string
          session_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "intake_messages_session_id_fkey"
            columns: ["session_id"]
            isOneToOne: false
            referencedRelation: "intake_sessions"
            referencedColumns: ["id"]
          },
        ]
      }
      intake_sessions: {
        Row: {
          admin_notes: string | null
          binding_id: string
          created_at: string
          expires_at: string
          id: string
          last_activity_at: string
          listing_id: string | null
          pending_requests: Json
          rejection_reason: string | null
          status: string
          submitted_at: string | null
          updated_at: string
          vendor_id: string
        }
        Insert: {
          admin_notes?: string | null
          binding_id: string
          created_at?: string
          expires_at?: string
          id?: string
          last_activity_at?: string
          listing_id?: string | null
          pending_requests?: Json
          rejection_reason?: string | null
          status?: string
          submitted_at?: string | null
          updated_at?: string
          vendor_id: string
        }
        Update: {
          admin_notes?: string | null
          binding_id?: string
          created_at?: string
          expires_at?: string
          id?: string
          last_activity_at?: string
          listing_id?: string | null
          pending_requests?: Json
          rejection_reason?: string | null
          status?: string
          submitted_at?: string | null
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "intake_sessions_binding_id_fkey"
            columns: ["binding_id"]
            isOneToOne: false
            referencedRelation: "intake_vendor_bindings"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "intake_sessions_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "intake_sessions_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "intake_sessions_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      intake_vendor_bindings: {
        Row: {
          consent_source: string
          created_at: string
          id: string
          msisdn: string
          opted_in_at: string
          opted_out_at: string | null
          updated_at: string
          vendor_id: string
        }
        Insert: {
          consent_source: string
          created_at?: string
          id?: string
          msisdn: string
          opted_in_at?: string
          opted_out_at?: string | null
          updated_at?: string
          vendor_id: string
        }
        Update: {
          consent_source?: string
          created_at?: string
          id?: string
          msisdn?: string
          opted_in_at?: string
          opted_out_at?: string | null
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "intake_vendor_bindings_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "intake_vendor_bindings_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      intercity_rate_cards: {
        Row: {
          active: boolean
          carrier_name: string
          confidence: string
          created_at: string
          destination_town: string
          effective_from: string
          id: string
          large_is_minimum: boolean
          large_parcel_ngwee: number | null
          liability_note: string | null
          medium_parcel_ngwee: number | null
          origin_town: string
          province: string
          small_parcel_ngwee: number | null
          source: string
          updated_at: string
        }
        Insert: {
          active?: boolean
          carrier_name: string
          confidence?: string
          created_at?: string
          destination_town: string
          effective_from?: string
          id?: string
          large_is_minimum?: boolean
          large_parcel_ngwee?: number | null
          liability_note?: string | null
          medium_parcel_ngwee?: number | null
          origin_town?: string
          province: string
          small_parcel_ngwee?: number | null
          source: string
          updated_at?: string
        }
        Update: {
          active?: boolean
          carrier_name?: string
          confidence?: string
          created_at?: string
          destination_town?: string
          effective_from?: string
          id?: string
          large_is_minimum?: boolean
          large_parcel_ngwee?: number | null
          liability_note?: string | null
          medium_parcel_ngwee?: number | null
          origin_town?: string
          province?: string
          small_parcel_ngwee?: number | null
          source?: string
          updated_at?: string
        }
        Relationships: []
      }
      invoice_counters: {
        Row: {
          next_no: number
          series: string
        }
        Insert: {
          next_no?: number
          series: string
        }
        Update: {
          next_no?: number
          series?: string
        }
        Relationships: []
      }
      invoices: {
        Row: {
          created_at: string
          id: string
          no: number
          order_id: string
          series: string
          snapshot: Json
          vat_flag: boolean
          vat_ngwee: number
        }
        Insert: {
          created_at?: string
          id?: string
          no: number
          order_id: string
          series: string
          snapshot?: Json
          vat_flag?: boolean
          vat_ngwee?: number
        }
        Update: {
          created_at?: string
          id?: string
          no?: number
          order_id?: string
          series?: string
          snapshot?: Json
          vat_flag?: boolean
          vat_ngwee?: number
        }
        Relationships: [
          {
            foreignKeyName: "invoices_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
        ]
      }
      job_quotes: {
        Row: {
          amount_ngwee: number
          created_at: string
          expires_at: string | null
          id: string
          job_id: string
          message: string | null
          provider_vendor_id: string
          status: string
          updated_at: string
        }
        Insert: {
          amount_ngwee: number
          created_at?: string
          expires_at?: string | null
          id?: string
          job_id: string
          message?: string | null
          provider_vendor_id: string
          status?: string
          updated_at?: string
        }
        Update: {
          amount_ngwee?: number
          created_at?: string
          expires_at?: string | null
          id?: string
          job_id?: string
          message?: string | null
          provider_vendor_id?: string
          status?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "job_quotes_job_id_fkey"
            columns: ["job_id"]
            isOneToOne: false
            referencedRelation: "jobs"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "job_quotes_provider_vendor_id_fkey"
            columns: ["provider_vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "job_quotes_provider_vendor_id_fkey"
            columns: ["provider_vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      jobs: {
        Row: {
          budget_band_max_ngwee: number | null
          budget_band_min_ngwee: number | null
          category: string
          created_at: string
          customer_id: string
          description: string
          id: string
          preferred_date: string | null
          status: string
          updated_at: string
        }
        Insert: {
          budget_band_max_ngwee?: number | null
          budget_band_min_ngwee?: number | null
          category: string
          created_at?: string
          customer_id: string
          description: string
          id?: string
          preferred_date?: string | null
          status?: string
          updated_at?: string
        }
        Update: {
          budget_band_max_ngwee?: number | null
          budget_band_min_ngwee?: number | null
          category?: string
          created_at?: string
          customer_id?: string
          description?: string
          id?: string
          preferred_date?: string | null
          status?: string
          updated_at?: string
        }
        Relationships: []
      }
      kyc_records: {
        Row: {
          created_at: string
          decision_reason: string | null
          doc_storage_paths: string[]
          id: string
          lifecycle_reason: string | null
          momo_name_match: Json | null
          reviewed_at: string | null
          reviewed_by: string | null
          reviewer_notes: string | null
          status: string
          tier: number
          updated_at: string
          vendor_id: string
        }
        Insert: {
          created_at?: string
          decision_reason?: string | null
          doc_storage_paths?: string[]
          id?: string
          lifecycle_reason?: string | null
          momo_name_match?: Json | null
          reviewed_at?: string | null
          reviewed_by?: string | null
          reviewer_notes?: string | null
          status?: string
          tier: number
          updated_at?: string
          vendor_id: string
        }
        Update: {
          created_at?: string
          decision_reason?: string | null
          doc_storage_paths?: string[]
          id?: string
          lifecycle_reason?: string | null
          momo_name_match?: Json | null
          reviewed_at?: string | null
          reviewed_by?: string | null
          reviewer_notes?: string | null
          status?: string
          tier?: number
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "kyc_records_reviewed_by_fkey"
            columns: ["reviewed_by"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "kyc_records_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "kyc_records_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      ledger_accounts: {
        Row: {
          created_at: string
          id: string
          kind: string
          updated_at: string
          vendor_id: string | null
        }
        Insert: {
          created_at?: string
          id?: string
          kind: string
          updated_at?: string
          vendor_id?: string | null
        }
        Update: {
          created_at?: string
          id?: string
          kind?: string
          updated_at?: string
          vendor_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "ledger_accounts_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "ledger_accounts_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      ledger_postings: {
        Row: {
          account_id: string
          amount_ngwee: number
          created_at: string
          id: string
          transaction_id: string
        }
        Insert: {
          account_id: string
          amount_ngwee: number
          created_at?: string
          id?: string
          transaction_id: string
        }
        Update: {
          account_id?: string
          amount_ngwee?: number
          created_at?: string
          id?: string
          transaction_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "ledger_postings_account_id_fkey"
            columns: ["account_id"]
            isOneToOne: false
            referencedRelation: "ledger_accounts"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "ledger_postings_transaction_id_fkey"
            columns: ["transaction_id"]
            isOneToOne: false
            referencedRelation: "ledger_transactions"
            referencedColumns: ["id"]
          },
        ]
      }
      ledger_transactions: {
        Row: {
          checkout_group_id: string | null
          created_at: string
          id: string
          idempotency_key: string | null
          kind: string
          order_id: string | null
          payment_id: string | null
          payout_id: string | null
          refund_id: string | null
        }
        Insert: {
          checkout_group_id?: string | null
          created_at?: string
          id?: string
          idempotency_key?: string | null
          kind: string
          order_id?: string | null
          payment_id?: string | null
          payout_id?: string | null
          refund_id?: string | null
        }
        Update: {
          checkout_group_id?: string | null
          created_at?: string
          id?: string
          idempotency_key?: string | null
          kind?: string
          order_id?: string | null
          payment_id?: string | null
          payout_id?: string | null
          refund_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "ledger_transactions_checkout_group_id_fkey"
            columns: ["checkout_group_id"]
            isOneToOne: false
            referencedRelation: "checkout_groups"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "ledger_transactions_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "ledger_transactions_payment_id_fkey"
            columns: ["payment_id"]
            isOneToOne: false
            referencedRelation: "payments"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "ledger_transactions_payout_id_fkey"
            columns: ["payout_id"]
            isOneToOne: false
            referencedRelation: "payouts"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "ledger_transactions_refund_id_fkey"
            columns: ["refund_id"]
            isOneToOne: false
            referencedRelation: "refunds"
            referencedColumns: ["id"]
          },
        ]
      }
      listing_alert_subscriptions: {
        Row: {
          active: boolean
          baseline_price_ngwee: number | null
          created_at: string
          id: string
          kind: string
          last_notified_at: string | null
          listing_id: string
          target_price_ngwee: number | null
          updated_at: string
          user_id: string
        }
        Insert: {
          active?: boolean
          baseline_price_ngwee?: number | null
          created_at?: string
          id?: string
          kind: string
          last_notified_at?: string | null
          listing_id: string
          target_price_ngwee?: number | null
          updated_at?: string
          user_id: string
        }
        Update: {
          active?: boolean
          baseline_price_ngwee?: number | null
          created_at?: string
          id?: string
          kind?: string
          last_notified_at?: string | null
          listing_id?: string
          target_price_ngwee?: number | null
          updated_at?: string
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "listing_alert_subscriptions_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
        ]
      }
      listing_analytics: {
        Row: {
          day: string
          impressions: number
          listing_id: string
          pdp_views: number
          updated_at: string
        }
        Insert: {
          day: string
          impressions?: number
          listing_id: string
          pdp_views?: number
          updated_at?: string
        }
        Update: {
          day?: string
          impressions?: number
          listing_id?: string
          pdp_views?: number
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "listing_analytics_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
        ]
      }
      listing_evidence: {
        Row: {
          created_at: string
          evidence_type: string
          id: string
          listing_id: string
          reviewed_at: string | null
          reviewer_id: string | null
          reviewer_note: string | null
          storage_key: string
          verification_status: string
          visibility: string
        }
        Insert: {
          created_at?: string
          evidence_type: string
          id?: string
          listing_id: string
          reviewed_at?: string | null
          reviewer_id?: string | null
          reviewer_note?: string | null
          storage_key: string
          verification_status?: string
          visibility?: string
        }
        Update: {
          created_at?: string
          evidence_type?: string
          id?: string
          listing_id?: string
          reviewed_at?: string | null
          reviewer_id?: string | null
          reviewer_note?: string | null
          storage_key?: string
          verification_status?: string
          visibility?: string
        }
        Relationships: [
          {
            foreignKeyName: "listing_evidence_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
        ]
      }
      listing_images: {
        Row: {
          cloudinary_public_id: string
          content_sha256: string | null
          created_at: string
          id: string
          listing_id: string
          position: number
          updated_at: string
        }
        Insert: {
          cloudinary_public_id: string
          content_sha256?: string | null
          created_at?: string
          id?: string
          listing_id: string
          position: number
          updated_at?: string
        }
        Update: {
          cloudinary_public_id?: string
          content_sha256?: string | null
          created_at?: string
          id?: string
          listing_id?: string
          position?: number
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "listing_images_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
        ]
      }
      listing_location_stock: {
        Row: {
          created_at: string
          listing_id: string
          location_id: string
          stock_qty: number
          updated_at: string
        }
        Insert: {
          created_at?: string
          listing_id: string
          location_id: string
          stock_qty?: number
          updated_at?: string
        }
        Update: {
          created_at?: string
          listing_id?: string
          location_id?: string
          stock_qty?: number
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "listing_location_stock_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "listing_location_stock_location_id_fkey"
            columns: ["location_id"]
            isOneToOne: false
            referencedRelation: "vendor_locations"
            referencedColumns: ["id"]
          },
        ]
      }
      listing_option_groups: {
        Row: {
          created_at: string
          display: string
          id: string
          kind: string
          listing_id: string
          name: string
          position: number
          required: boolean
        }
        Insert: {
          created_at?: string
          display?: string
          id?: string
          kind?: string
          listing_id: string
          name: string
          position?: number
          required?: boolean
        }
        Update: {
          created_at?: string
          display?: string
          id?: string
          kind?: string
          listing_id?: string
          name?: string
          position?: number
          required?: boolean
        }
        Relationships: [
          {
            foreignKeyName: "listing_option_groups_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
        ]
      }
      listing_option_values: {
        Row: {
          created_at: string
          deterministic: boolean
          group_id: string
          id: string
          label: string
          position: number
          price_delta_ngwee: number
          swatch_hex: string | null
        }
        Insert: {
          created_at?: string
          deterministic?: boolean
          group_id: string
          id?: string
          label: string
          position?: number
          price_delta_ngwee?: number
          swatch_hex?: string | null
        }
        Update: {
          created_at?: string
          deterministic?: boolean
          group_id?: string
          id?: string
          label?: string
          position?: number
          price_delta_ngwee?: number
          swatch_hex?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "listing_option_values_group_id_fkey"
            columns: ["group_id"]
            isOneToOne: false
            referencedRelation: "listing_option_groups"
            referencedColumns: ["id"]
          },
        ]
      }
      listing_specification_snapshots: {
        Row: {
          created_at: string
          customer_id: string
          deterministic_price_ngwee: number | null
          expires_at: string | null
          id: string
          listing_id: string
          reference_public_ids: string[]
          selected_option_value_ids: string[]
          specification: Json
          status: string
        }
        Insert: {
          created_at?: string
          customer_id: string
          deterministic_price_ngwee?: number | null
          expires_at?: string | null
          id?: string
          listing_id: string
          reference_public_ids?: string[]
          selected_option_value_ids?: string[]
          specification?: Json
          status?: string
        }
        Update: {
          created_at?: string
          customer_id?: string
          deterministic_price_ngwee?: number | null
          expires_at?: string | null
          id?: string
          listing_id?: string
          reference_public_ids?: string[]
          selected_option_value_ids?: string[]
          specification?: Json
          status?: string
        }
        Relationships: [
          {
            foreignKeyName: "listing_specification_snapshots_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
        ]
      }
      listing_view_dedup: {
        Row: {
          created_at: string
          day: string
          listing_id: string
          session_id: string
          surface: string
          view_kind: string
        }
        Insert: {
          created_at?: string
          day: string
          listing_id: string
          session_id: string
          surface?: string
          view_kind: string
        }
        Update: {
          created_at?: string
          day?: string
          listing_id?: string
          session_id?: string
          surface?: string
          view_kind?: string
        }
        Relationships: [
          {
            foreignKeyName: "listing_view_dedup_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
        ]
      }
      merch_slots: {
        Row: {
          active: boolean
          created_at: string
          id: string
          payload: Json
          position: number
          schedule_from: string | null
          schedule_to: string | null
          slot_key: string
          updated_at: string
          variant_key: string
        }
        Insert: {
          active?: boolean
          created_at?: string
          id?: string
          payload?: Json
          position?: number
          schedule_from?: string | null
          schedule_to?: string | null
          slot_key: string
          updated_at?: string
          variant_key: string
        }
        Update: {
          active?: boolean
          created_at?: string
          id?: string
          payload?: Json
          position?: number
          schedule_from?: string | null
          schedule_to?: string | null
          slot_key?: string
          updated_at?: string
          variant_key?: string
        }
        Relationships: []
      }
      notification_outbox: {
        Row: {
          attempts: number
          channel: string
          created_at: string
          dedupe_key: string
          id: string
          next_retry_at: string | null
          payload: Json
          status: string
          template: string | null
          updated_at: string
        }
        Insert: {
          attempts?: number
          channel: string
          created_at?: string
          dedupe_key: string
          id?: string
          next_retry_at?: string | null
          payload?: Json
          status?: string
          template?: string | null
          updated_at?: string
        }
        Update: {
          attempts?: number
          channel?: string
          created_at?: string
          dedupe_key?: string
          id?: string
          next_retry_at?: string | null
          payload?: Json
          status?: string
          template?: string | null
          updated_at?: string
        }
        Relationships: []
      }
      offer_gift_reservations: {
        Row: {
          created_at: string
          id: string
          offer_id: string
          order_id: string
          order_item_id: string
          qty: number
          released_at: string | null
          status: string
        }
        Insert: {
          created_at?: string
          id?: string
          offer_id: string
          order_id: string
          order_item_id: string
          qty: number
          released_at?: string | null
          status?: string
        }
        Update: {
          created_at?: string
          id?: string
          offer_id?: string
          order_id?: string
          order_item_id?: string
          qty?: number
          released_at?: string | null
          status?: string
        }
        Relationships: [
          {
            foreignKeyName: "offer_gift_reservations_offer_id_fkey"
            columns: ["offer_id"]
            isOneToOne: false
            referencedRelation: "offers"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "offer_gift_reservations_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "offer_gift_reservations_order_item_id_fkey"
            columns: ["order_item_id"]
            isOneToOne: true
            referencedRelation: "order_items"
            referencedColumns: ["id"]
          },
        ]
      }
      offer_items: {
        Row: {
          created_at: string
          event_id: string | null
          id: string
          item_kind: string
          listing_id: string | null
          offer_id: string
          qty: number
          role: string
          service_id: string | null
          sort_order: number
          updated_at: string
        }
        Insert: {
          created_at?: string
          event_id?: string | null
          id?: string
          item_kind: string
          listing_id?: string | null
          offer_id: string
          qty?: number
          role: string
          service_id?: string | null
          sort_order?: number
          updated_at?: string
        }
        Update: {
          created_at?: string
          event_id?: string | null
          id?: string
          item_kind?: string
          listing_id?: string | null
          offer_id?: string
          qty?: number
          role?: string
          service_id?: string | null
          sort_order?: number
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "offer_items_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "offer_items_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "offer_items_offer_id_fkey"
            columns: ["offer_id"]
            isOneToOne: false
            referencedRelation: "offers"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "offer_items_service_id_fkey"
            columns: ["service_id"]
            isOneToOne: false
            referencedRelation: "services"
            referencedColumns: ["id"]
          },
        ]
      }
      offers: {
        Row: {
          addon_percent_off: number | null
          admin_note: string | null
          bundle_price_ngwee: number | null
          bundle_pricing: string | null
          buy_n: number | null
          buy_qty: number | null
          created_at: string
          created_by: string | null
          ends_at: string | null
          get_qty: number | null
          gift_stock_reserved: number
          gift_stock_total: number | null
          id: string
          max_applications_per_order: number
          offer_type: string
          paused_by_admin: boolean
          pay_m: number | null
          per_customer_limit: number | null
          starts_at: string
          status: string
          title: string
          updated_at: string
          updated_by: string | null
          vendor_id: string
        }
        Insert: {
          addon_percent_off?: number | null
          admin_note?: string | null
          bundle_price_ngwee?: number | null
          bundle_pricing?: string | null
          buy_n?: number | null
          buy_qty?: number | null
          created_at?: string
          created_by?: string | null
          ends_at?: string | null
          get_qty?: number | null
          gift_stock_reserved?: number
          gift_stock_total?: number | null
          id?: string
          max_applications_per_order?: number
          offer_type: string
          paused_by_admin?: boolean
          pay_m?: number | null
          per_customer_limit?: number | null
          starts_at?: string
          status?: string
          title: string
          updated_at?: string
          updated_by?: string | null
          vendor_id: string
        }
        Update: {
          addon_percent_off?: number | null
          admin_note?: string | null
          bundle_price_ngwee?: number | null
          bundle_pricing?: string | null
          buy_n?: number | null
          buy_qty?: number | null
          created_at?: string
          created_by?: string | null
          ends_at?: string | null
          get_qty?: number | null
          gift_stock_reserved?: number
          gift_stock_total?: number | null
          id?: string
          max_applications_per_order?: number
          offer_type?: string
          paused_by_admin?: boolean
          pay_m?: number | null
          per_customer_limit?: number | null
          starts_at?: string
          status?: string
          title?: string
          updated_at?: string
          updated_by?: string | null
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "offers_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "offers_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      order_events: {
        Row: {
          actor: string | null
          created_at: string
          from_status: string | null
          id: string
          note: string | null
          order_id: string
          to_status: string | null
        }
        Insert: {
          actor?: string | null
          created_at?: string
          from_status?: string | null
          id?: string
          note?: string | null
          order_id: string
          to_status?: string | null
        }
        Update: {
          actor?: string | null
          created_at?: string
          from_status?: string | null
          id?: string
          note?: string | null
          order_id?: string
          to_status?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "order_events_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
        ]
      }
      order_item_products: {
        Row: {
          listing_id: string
          listing_snapshot: Json
          listing_variant_id: string | null
          order_item_id: string
          product_id: string | null
          specification_snapshot_id: string | null
          variant_snapshot: Json
        }
        Insert: {
          listing_id: string
          listing_snapshot?: Json
          listing_variant_id?: string | null
          order_item_id: string
          product_id?: string | null
          specification_snapshot_id?: string | null
          variant_snapshot?: Json
        }
        Update: {
          listing_id?: string
          listing_snapshot?: Json
          listing_variant_id?: string | null
          order_item_id?: string
          product_id?: string | null
          specification_snapshot_id?: string | null
          variant_snapshot?: Json
        }
        Relationships: [
          {
            foreignKeyName: "order_item_products_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "order_item_products_listing_variant_id_fkey"
            columns: ["listing_variant_id"]
            isOneToOne: false
            referencedRelation: "vendor_listing_variants"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "order_item_products_order_item_id_fkey"
            columns: ["order_item_id"]
            isOneToOne: true
            referencedRelation: "order_items"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "order_item_products_product_id_fkey"
            columns: ["product_id"]
            isOneToOne: false
            referencedRelation: "products"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "order_item_products_specification_snapshot_id_fkey"
            columns: ["specification_snapshot_id"]
            isOneToOne: false
            referencedRelation: "listing_specification_snapshots"
            referencedColumns: ["id"]
          },
        ]
      }
      order_item_services: {
        Row: {
          job_id: string | null
          order_item_id: string
          quote_id: string | null
        }
        Insert: {
          job_id?: string | null
          order_item_id: string
          quote_id?: string | null
        }
        Update: {
          job_id?: string | null
          order_item_id?: string
          quote_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "order_item_services_job_id_fkey"
            columns: ["job_id"]
            isOneToOne: false
            referencedRelation: "jobs"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "order_item_services_order_item_id_fkey"
            columns: ["order_item_id"]
            isOneToOne: true
            referencedRelation: "order_items"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "order_item_services_quote_id_fkey"
            columns: ["quote_id"]
            isOneToOne: false
            referencedRelation: "job_quotes"
            referencedColumns: ["id"]
          },
        ]
      }
      order_item_stock_consumption: {
        Row: {
          created_at: string
          listing_id: string
          listing_qty: number
          listing_variant_id: string | null
          location_id: string | null
          order_id: string
          order_item_id: string
          released_at: string | null
          variant_qty: number
        }
        Insert: {
          created_at?: string
          listing_id: string
          listing_qty?: number
          listing_variant_id?: string | null
          location_id?: string | null
          order_id: string
          order_item_id: string
          released_at?: string | null
          variant_qty?: number
        }
        Update: {
          created_at?: string
          listing_id?: string
          listing_qty?: number
          listing_variant_id?: string | null
          location_id?: string | null
          order_id?: string
          order_item_id?: string
          released_at?: string | null
          variant_qty?: number
        }
        Relationships: [
          {
            foreignKeyName: "order_item_stock_consumption_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "order_item_stock_consumption_listing_variant_id_fkey"
            columns: ["listing_variant_id"]
            isOneToOne: false
            referencedRelation: "vendor_listing_variants"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "order_item_stock_consumption_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "order_item_stock_consumption_order_item_id_fkey"
            columns: ["order_item_id"]
            isOneToOne: true
            referencedRelation: "order_items"
            referencedColumns: ["id"]
          },
        ]
      }
      order_item_tickets: {
        Row: {
          attendee_names: Json | null
          instance_id: string
          order_item_id: string
          ticket_type_id: string
        }
        Insert: {
          attendee_names?: Json | null
          instance_id: string
          order_item_id: string
          ticket_type_id: string
        }
        Update: {
          attendee_names?: Json | null
          instance_id?: string
          order_item_id?: string
          ticket_type_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "order_item_tickets_instance_id_fkey"
            columns: ["instance_id"]
            isOneToOne: false
            referencedRelation: "event_instances"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "order_item_tickets_order_item_id_fkey"
            columns: ["order_item_id"]
            isOneToOne: true
            referencedRelation: "order_items"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "order_item_tickets_ticket_type_id_fkey"
            columns: ["ticket_type_id"]
            isOneToOne: false
            referencedRelation: "ticket_types"
            referencedColumns: ["id"]
          },
        ]
      }
      order_items: {
        Row: {
          created_at: string
          id: string
          is_offer_gift: boolean
          item_kind: string
          list_unit_price_ngwee: number | null
          offer_discount_ngwee: number
          offer_id: string | null
          offer_parent_item_id: string | null
          offer_snapshot: Json
          order_id: string
          product_snapshot: Json
          qty: number
          title_snapshot: string | null
          unit_price_ngwee: number
          updated_at: string
        }
        Insert: {
          created_at?: string
          id?: string
          is_offer_gift?: boolean
          item_kind: string
          list_unit_price_ngwee?: number | null
          offer_discount_ngwee?: number
          offer_id?: string | null
          offer_parent_item_id?: string | null
          offer_snapshot?: Json
          order_id: string
          product_snapshot?: Json
          qty: number
          title_snapshot?: string | null
          unit_price_ngwee: number
          updated_at?: string
        }
        Update: {
          created_at?: string
          id?: string
          is_offer_gift?: boolean
          item_kind?: string
          list_unit_price_ngwee?: number | null
          offer_discount_ngwee?: number
          offer_id?: string | null
          offer_parent_item_id?: string | null
          offer_snapshot?: Json
          order_id?: string
          product_snapshot?: Json
          qty?: number
          title_snapshot?: string | null
          unit_price_ngwee?: number
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "order_items_offer_id_fkey"
            columns: ["offer_id"]
            isOneToOne: false
            referencedRelation: "offers"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "order_items_offer_parent_item_id_fkey"
            columns: ["offer_parent_item_id"]
            isOneToOne: false
            referencedRelation: "order_items"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "order_items_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
        ]
      }
      order_money_gates: {
        Row: {
          created_at: string
          gate: string
          order_id: string
        }
        Insert: {
          created_at?: string
          gate: string
          order_id: string
        }
        Update: {
          created_at?: string
          gate?: string
          order_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "order_money_gates_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: true
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
        ]
      }
      orders: {
        Row: {
          address_id: string | null
          checkout_group_id: string
          cod: boolean
          cod_phone_confirmed_at: string | null
          cod_phone_confirmed_by: string | null
          commission_snapshot: Json
          coupon_discount_ngwee: number
          coupon_funder: string | null
          coupon_redemption_id: string | null
          created_at: string
          customer_id: string
          deliver_together: boolean
          delivery_fee_ngwee: number
          delivery_funded_ngwee: number
          delivery_funding: string
          delivery_zone: string | null
          fulfilment: string
          fx_snapshot: Json
          id: string
          is_gift: boolean
          order_lane: string
          pickup_collected_at: string | null
          pickup_location_id: string | null
          pickup_pin_hash: string | null
          pickup_qr_secret: string | null
          pickup_token_version: number
          platform_fee_ngwee: number
          ready_at: string | null
          seller_smart_invoice_no: string | null
          seller_smart_invoice_no_set_at: string | null
          status: string
          updated_at: string
          vendor_id: string
        }
        Insert: {
          address_id?: string | null
          checkout_group_id: string
          cod?: boolean
          cod_phone_confirmed_at?: string | null
          cod_phone_confirmed_by?: string | null
          commission_snapshot?: Json
          coupon_discount_ngwee?: number
          coupon_funder?: string | null
          coupon_redemption_id?: string | null
          created_at?: string
          customer_id: string
          deliver_together?: boolean
          delivery_fee_ngwee?: number
          delivery_funded_ngwee?: number
          delivery_funding?: string
          delivery_zone?: string | null
          fulfilment: string
          fx_snapshot?: Json
          id?: string
          is_gift?: boolean
          order_lane?: string
          pickup_collected_at?: string | null
          pickup_location_id?: string | null
          pickup_pin_hash?: string | null
          pickup_qr_secret?: string | null
          pickup_token_version?: number
          platform_fee_ngwee?: number
          ready_at?: string | null
          seller_smart_invoice_no?: string | null
          seller_smart_invoice_no_set_at?: string | null
          status?: string
          updated_at?: string
          vendor_id: string
        }
        Update: {
          address_id?: string | null
          checkout_group_id?: string
          cod?: boolean
          cod_phone_confirmed_at?: string | null
          cod_phone_confirmed_by?: string | null
          commission_snapshot?: Json
          coupon_discount_ngwee?: number
          coupon_funder?: string | null
          coupon_redemption_id?: string | null
          created_at?: string
          customer_id?: string
          deliver_together?: boolean
          delivery_fee_ngwee?: number
          delivery_funded_ngwee?: number
          delivery_funding?: string
          delivery_zone?: string | null
          fulfilment?: string
          fx_snapshot?: Json
          id?: string
          is_gift?: boolean
          order_lane?: string
          pickup_collected_at?: string | null
          pickup_location_id?: string | null
          pickup_pin_hash?: string | null
          pickup_qr_secret?: string | null
          pickup_token_version?: number
          platform_fee_ngwee?: number
          ready_at?: string | null
          seller_smart_invoice_no?: string | null
          seller_smart_invoice_no_set_at?: string | null
          status?: string
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "orders_address_id_fkey"
            columns: ["address_id"]
            isOneToOne: false
            referencedRelation: "addresses"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "orders_checkout_group_id_fkey"
            columns: ["checkout_group_id"]
            isOneToOne: false
            referencedRelation: "checkout_groups"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "orders_coupon_redemption_id_fkey"
            columns: ["coupon_redemption_id"]
            isOneToOne: false
            referencedRelation: "coupon_redemptions"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "orders_pickup_location_id_fkey"
            columns: ["pickup_location_id"]
            isOneToOne: false
            referencedRelation: "vendor_locations"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "orders_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "orders_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      organiser_advance_debts: {
        Row: {
          amount_ngwee: number
          blacklisted_at: string | null
          created_at: string
          due_at: string
          event_id: string
          id: string
          legal_followup_at: string | null
          order_id: string
          recovered_ngwee: number
          status: string
          suspended_at: string | null
          updated_at: string
          vendor_id: string
        }
        Insert: {
          amount_ngwee: number
          blacklisted_at?: string | null
          created_at?: string
          due_at: string
          event_id: string
          id?: string
          legal_followup_at?: string | null
          order_id: string
          recovered_ngwee?: number
          status?: string
          suspended_at?: string | null
          updated_at?: string
          vendor_id: string
        }
        Update: {
          amount_ngwee?: number
          blacklisted_at?: string | null
          created_at?: string
          due_at?: string
          event_id?: string
          id?: string
          legal_followup_at?: string | null
          order_id?: string
          recovered_ngwee?: number
          status?: string
          suspended_at?: string | null
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "organiser_advance_debts_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "organiser_advance_debts_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: true
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "organiser_advance_debts_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "organiser_advance_debts_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      organiser_advance_undertakings: {
        Row: {
          accepted_at: string
          accepted_by: string
          created_at: string
          revoked_at: string | null
          terms_version: string
          updated_at: string
          vendor_id: string
        }
        Insert: {
          accepted_at?: string
          accepted_by: string
          created_at?: string
          revoked_at?: string | null
          terms_version: string
          updated_at?: string
          vendor_id: string
        }
        Update: {
          accepted_at?: string
          accepted_by?: string
          created_at?: string
          revoked_at?: string | null
          terms_version?: string
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "organiser_advance_undertakings_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: true
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "organiser_advance_undertakings_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: true
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      payment_collection_exceptions: {
        Row: {
          created_at: string
          first_observation: Json
          id: string
          latest_observation: Json
          occurrences: number
          payment_id: string
          provider_reference: string
          reason: string
          resolved_at: string | null
          updated_at: string
        }
        Insert: {
          created_at?: string
          first_observation: Json
          id?: string
          latest_observation: Json
          occurrences?: number
          payment_id: string
          provider_reference: string
          reason: string
          resolved_at?: string | null
          updated_at?: string
        }
        Update: {
          created_at?: string
          first_observation?: Json
          id?: string
          latest_observation?: Json
          occurrences?: number
          payment_id?: string
          provider_reference?: string
          reason?: string
          resolved_at?: string | null
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "payment_collection_exceptions_payment_id_fkey"
            columns: ["payment_id"]
            isOneToOne: false
            referencedRelation: "payments"
            referencedColumns: ["id"]
          },
        ]
      }
      payment_collection_receipts: {
        Row: {
          accepted_at: string
          canonical_status_verified_at: string | null
          payment_id: string
          provider_reference: string
          receipt_identity: Json
        }
        Insert: {
          accepted_at?: string
          canonical_status_verified_at?: string | null
          payment_id: string
          provider_reference: string
          receipt_identity: Json
        }
        Update: {
          accepted_at?: string
          canonical_status_verified_at?: string | null
          payment_id?: string
          provider_reference?: string
          receipt_identity?: Json
        }
        Relationships: [
          {
            foreignKeyName: "payment_collection_receipts_payment_id_fkey"
            columns: ["payment_id"]
            isOneToOne: true
            referencedRelation: "payments"
            referencedColumns: ["id"]
          },
        ]
      }
      payments: {
        Row: {
          amount_ngwee: number
          checkout_group_id: string
          created_at: string
          id: string
          lenco_reference: string
          provider: string
          rail: string
          raw: Json
          status: string
          updated_at: string
        }
        Insert: {
          amount_ngwee: number
          checkout_group_id: string
          created_at?: string
          id?: string
          lenco_reference: string
          provider: string
          rail: string
          raw?: Json
          status?: string
          updated_at?: string
        }
        Update: {
          amount_ngwee?: number
          checkout_group_id?: string
          created_at?: string
          id?: string
          lenco_reference?: string
          provider?: string
          rail?: string
          raw?: Json
          status?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "payments_checkout_group_id_fkey"
            columns: ["checkout_group_id"]
            isOneToOne: false
            referencedRelation: "checkout_groups"
            referencedColumns: ["id"]
          },
        ]
      }
      payouts: {
        Row: {
          amount_ngwee: number
          created_at: string
          id: string
          lenco_reference: string
          payout_kind: string
          rail: string
          resolve_snapshot: Json
          status: string
          updated_at: string
          vendor_id: string
        }
        Insert: {
          amount_ngwee: number
          created_at?: string
          id?: string
          lenco_reference: string
          payout_kind?: string
          rail: string
          resolve_snapshot?: Json
          status?: string
          updated_at?: string
          vendor_id: string
        }
        Update: {
          amount_ngwee?: number
          created_at?: string
          id?: string
          lenco_reference?: string
          payout_kind?: string
          rail?: string
          resolve_snapshot?: Json
          status?: string
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "payouts_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "payouts_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      phone_discovery: {
        Row: {
          enabled: boolean
          phone_hash: string
          updated_at: string
          user_id: string
        }
        Insert: {
          enabled?: boolean
          phone_hash: string
          updated_at?: string
          user_id: string
        }
        Update: {
          enabled?: boolean
          phone_hash?: string
          updated_at?: string
          user_id?: string
        }
        Relationships: []
      }
      platform_config: {
        Row: {
          created_at: string
          description: string | null
          key: string
          updated_at: string
          value: Json
        }
        Insert: {
          created_at?: string
          description?: string | null
          key: string
          updated_at?: string
          value: Json
        }
        Update: {
          created_at?: string
          description?: string | null
          key?: string
          updated_at?: string
          value?: Json
        }
        Relationships: []
      }
      points_ledger: {
        Row: {
          actor: string | null
          created_at: string
          id: string
          idempotency_key: string
          note: string | null
          order_id: string | null
          points: number
          reason: string
          reverses_entry_id: string | null
          review_id: string | null
          user_id: string
        }
        Insert: {
          actor?: string | null
          created_at?: string
          id?: string
          idempotency_key: string
          note?: string | null
          order_id?: string | null
          points: number
          reason: string
          reverses_entry_id?: string | null
          review_id?: string | null
          user_id: string
        }
        Update: {
          actor?: string | null
          created_at?: string
          id?: string
          idempotency_key?: string
          note?: string | null
          order_id?: string | null
          points?: number
          reason?: string
          reverses_entry_id?: string | null
          review_id?: string | null
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "points_ledger_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "points_ledger_reverses_entry_id_fkey"
            columns: ["reverses_entry_id"]
            isOneToOne: false
            referencedRelation: "points_ledger"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "points_ledger_review_id_fkey"
            columns: ["review_id"]
            isOneToOne: false
            referencedRelation: "reviews"
            referencedColumns: ["id"]
          },
        ]
      }
      privacy_consents: {
        Row: {
          granted: boolean
          id: string
          purpose: string
          recorded_at: string
          source: string
          user_id: string
          version: string
        }
        Insert: {
          granted: boolean
          id?: string
          purpose: string
          recorded_at?: string
          source: string
          user_id: string
          version: string
        }
        Update: {
          granted?: boolean
          id?: string
          purpose?: string
          recorded_at?: string
          source?: string
          user_id?: string
          version?: string
        }
        Relationships: []
      }
      product_answers: {
        Row: {
          author_role: string
          author_user_id: string | null
          body: string
          created_at: string
          flag_count: number
          id: string
          question_id: string
          status: string
          updated_at: string
          vendor_id: string | null
        }
        Insert: {
          author_role: string
          author_user_id?: string | null
          body: string
          created_at?: string
          flag_count?: number
          id?: string
          question_id: string
          status?: string
          updated_at?: string
          vendor_id?: string | null
        }
        Update: {
          author_role?: string
          author_user_id?: string | null
          body?: string
          created_at?: string
          flag_count?: number
          id?: string
          question_id?: string
          status?: string
          updated_at?: string
          vendor_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "product_answers_question_id_fkey"
            columns: ["question_id"]
            isOneToOne: false
            referencedRelation: "product_questions"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "product_answers_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "product_answers_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      product_images: {
        Row: {
          cloudinary_public_id: string
          content_sha256: string | null
          created_at: string
          created_by: string | null
          id: string
          position: number
          product_id: string
          source_listing_image_id: string | null
          updated_at: string
        }
        Insert: {
          cloudinary_public_id: string
          content_sha256?: string | null
          created_at?: string
          created_by?: string | null
          id?: string
          position: number
          product_id: string
          source_listing_image_id?: string | null
          updated_at?: string
        }
        Update: {
          cloudinary_public_id?: string
          content_sha256?: string | null
          created_at?: string
          created_by?: string | null
          id?: string
          position?: number
          product_id?: string
          source_listing_image_id?: string | null
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "product_images_product_id_fkey"
            columns: ["product_id"]
            isOneToOne: false
            referencedRelation: "products"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "product_images_source_listing_image_id_fkey"
            columns: ["source_listing_image_id"]
            isOneToOne: false
            referencedRelation: "listing_images"
            referencedColumns: ["id"]
          },
        ]
      }
      product_questions: {
        Row: {
          asker_user_id: string | null
          body: string
          created_at: string
          flag_count: number
          id: string
          product_id: string
          status: string
          updated_at: string
        }
        Insert: {
          asker_user_id?: string | null
          body: string
          created_at?: string
          flag_count?: number
          id?: string
          product_id: string
          status?: string
          updated_at?: string
        }
        Update: {
          asker_user_id?: string | null
          body?: string
          created_at?: string
          flag_count?: number
          id?: string
          product_id?: string
          status?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "product_questions_product_id_fkey"
            columns: ["product_id"]
            isOneToOne: false
            referencedRelation: "products"
            referencedColumns: ["id"]
          },
        ]
      }
      product_relations: {
        Row: {
          created_at: string
          position: number
          product_id: string
          related_product_id: string
        }
        Insert: {
          created_at?: string
          position?: number
          product_id: string
          related_product_id: string
        }
        Update: {
          created_at?: string
          position?: number
          product_id?: string
          related_product_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "product_relations_product_id_fkey"
            columns: ["product_id"]
            isOneToOne: false
            referencedRelation: "products"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "product_relations_related_product_id_fkey"
            columns: ["related_product_id"]
            isOneToOne: false
            referencedRelation: "products"
            referencedColumns: ["id"]
          },
        ]
      }
      product_variant_groups: {
        Row: {
          created_at: string
          id: string
          name: string
          position: number
          product_id: string
          updated_at: string
        }
        Insert: {
          created_at?: string
          id?: string
          name: string
          position?: number
          product_id: string
          updated_at?: string
        }
        Update: {
          created_at?: string
          id?: string
          name?: string
          position?: number
          product_id?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "product_variant_groups_product_id_fkey"
            columns: ["product_id"]
            isOneToOne: false
            referencedRelation: "products"
            referencedColumns: ["id"]
          },
        ]
      }
      product_variant_values: {
        Row: {
          created_at: string
          group_id: string
          id: string
          position: number
          value: string
        }
        Insert: {
          created_at?: string
          group_id: string
          id?: string
          position?: number
          value: string
        }
        Update: {
          created_at?: string
          group_id?: string
          id?: string
          position?: number
          value?: string
        }
        Relationships: [
          {
            foreignKeyName: "product_variant_values_group_id_fkey"
            columns: ["group_id"]
            isOneToOne: false
            referencedRelation: "product_variant_groups"
            referencedColumns: ["id"]
          },
        ]
      }
      product_variants: {
        Row: {
          attributes: Json
          created_at: string
          id: string
          image_public_id: string | null
          option_value_ids: string[]
          product_id: string
          sku: string
          status: string
          updated_at: string
        }
        Insert: {
          attributes?: Json
          created_at?: string
          id?: string
          image_public_id?: string | null
          option_value_ids?: string[]
          product_id: string
          sku: string
          status?: string
          updated_at?: string
        }
        Update: {
          attributes?: Json
          created_at?: string
          id?: string
          image_public_id?: string | null
          option_value_ids?: string[]
          product_id?: string
          sku?: string
          status?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "product_variants_product_id_fkey"
            columns: ["product_id"]
            isOneToOne: false
            referencedRelation: "products"
            referencedColumns: ["id"]
          },
        ]
      }
      products: {
        Row: {
          aliases: string[]
          base_unit: string
          base_units_per_sale_unit_milli: number
          brand: string | null
          category_id: string
          commodity_grade: string | null
          commodity_key: string | null
          created_at: string
          description: string | null
          id: string
          merged_into_id: string | null
          name: string
          phase: number
          product_class: string
          sale_unit: string
          slug: string
          spec: Json
          status: string
          updated_at: string
        }
        Insert: {
          aliases?: string[]
          base_unit?: string
          base_units_per_sale_unit_milli?: number
          brand?: string | null
          category_id: string
          commodity_grade?: string | null
          commodity_key?: string | null
          created_at?: string
          description?: string | null
          id?: string
          merged_into_id?: string | null
          name: string
          phase?: number
          product_class?: string
          sale_unit?: string
          slug: string
          spec?: Json
          status?: string
          updated_at?: string
        }
        Update: {
          aliases?: string[]
          base_unit?: string
          base_units_per_sale_unit_milli?: number
          brand?: string | null
          category_id?: string
          commodity_grade?: string | null
          commodity_key?: string | null
          created_at?: string
          description?: string | null
          id?: string
          merged_into_id?: string | null
          name?: string
          phase?: number
          product_class?: string
          sale_unit?: string
          slug?: string
          spec?: Json
          status?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "products_category_id_fkey"
            columns: ["category_id"]
            isOneToOne: false
            referencedRelation: "categories"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "products_merged_into_id_fkey"
            columns: ["merged_into_id"]
            isOneToOne: false
            referencedRelation: "products"
            referencedColumns: ["id"]
          },
        ]
      }
      profile_birthdays: {
        Row: {
          adult_confirmed_at: string
          birth_day: number
          birth_month: number
          birth_year: number | null
          consent_at: string
          created_at: string
          last_changed_at: string
          updated_at: string
          user_id: string
        }
        Insert: {
          adult_confirmed_at: string
          birth_day: number
          birth_month: number
          birth_year?: number | null
          consent_at: string
          created_at?: string
          last_changed_at?: string
          updated_at?: string
          user_id: string
        }
        Update: {
          adult_confirmed_at?: string
          birth_day?: number
          birth_month?: number
          birth_year?: number | null
          consent_at?: string
          created_at?: string
          last_changed_at?: string
          updated_at?: string
          user_id?: string
        }
        Relationships: []
      }
      profiles: {
        Row: {
          contact_requests_from: string
          created_at: string
          deleted_at: string | null
          display_name: string | null
          dpa_consent_at: string | null
          id: string
          locale: string
          notif_prefs: Json
          phone: string | null
          updated_at: string
          whatsapp_opt_in_at: string | null
          whatsapp_stop_at: string | null
        }
        Insert: {
          contact_requests_from?: string
          created_at?: string
          deleted_at?: string | null
          display_name?: string | null
          dpa_consent_at?: string | null
          id: string
          locale?: string
          notif_prefs?: Json
          phone?: string | null
          updated_at?: string
          whatsapp_opt_in_at?: string | null
          whatsapp_stop_at?: string | null
        }
        Update: {
          contact_requests_from?: string
          created_at?: string
          deleted_at?: string | null
          display_name?: string | null
          dpa_consent_at?: string | null
          id?: string
          locale?: string
          notif_prefs?: Json
          phone?: string | null
          updated_at?: string
          whatsapp_opt_in_at?: string | null
          whatsapp_stop_at?: string | null
        }
        Relationships: []
      }
      prohibited_categories: {
        Row: {
          created_at: string
          key: string
          reason: string
          updated_at: string
        }
        Insert: {
          created_at?: string
          key: string
          reason: string
          updated_at?: string
        }
        Update: {
          created_at?: string
          key?: string
          reason?: string
          updated_at?: string
        }
        Relationships: []
      }
      promo_budgets: {
        Row: {
          cap_ngwee: number
          committed_ngwee: number
          month: string
          updated_at: string
        }
        Insert: {
          cap_ngwee: number
          committed_ngwee?: number
          month: string
          updated_at?: string
        }
        Update: {
          cap_ngwee?: number
          committed_ngwee?: number
          month?: string
          updated_at?: string
        }
        Relationships: []
      }
      qa_flags: {
        Row: {
          created_at: string
          item_id: string
          kind: string
          user_id: string
        }
        Insert: {
          created_at?: string
          item_id: string
          kind: string
          user_id: string
        }
        Update: {
          created_at?: string
          item_id?: string
          kind?: string
          user_id?: string
        }
        Relationships: []
      }
      rate_counters: {
        Row: {
          count: number
          expires_at: string
          id: string
          key: string
          scope: string
          window_start: string
        }
        Insert: {
          count?: number
          expires_at: string
          id?: string
          key: string
          scope: string
          window_start: string
        }
        Update: {
          count?: number
          expires_at?: string
          id?: string
          key?: string
          scope?: string
          window_start?: string
        }
        Relationships: []
      }
      reconciliation_report_versions: {
        Row: {
          created_at: string
          currency: string
          cutoff_utc: string
          discrepancies: Json
          id: string
          input_fingerprint: string
          input_hashes: Json
          matcher_version: string
          parent_id: string | null
          parent_version_number: number | null
          policy_version: string
          provider_account_id: string
          report_date: string
          schema_version: string
          source_version: string
          summary: Json
          version_number: number
        }
        Insert: {
          created_at?: string
          currency: string
          cutoff_utc: string
          discrepancies: Json
          id?: string
          input_fingerprint: string
          input_hashes: Json
          matcher_version: string
          parent_id?: string | null
          parent_version_number?: number | null
          policy_version: string
          provider_account_id: string
          report_date: string
          schema_version: string
          source_version: string
          summary: Json
          version_number: number
        }
        Update: {
          created_at?: string
          currency?: string
          cutoff_utc?: string
          discrepancies?: Json
          id?: string
          input_fingerprint?: string
          input_hashes?: Json
          matcher_version?: string
          parent_id?: string | null
          parent_version_number?: number | null
          policy_version?: string
          provider_account_id?: string
          report_date?: string
          schema_version?: string
          source_version?: string
          summary?: Json
          version_number?: number
        }
        Relationships: [
          {
            foreignKeyName: "reconciliation_version_parent"
            columns: [
              "parent_id",
              "provider_account_id",
              "currency",
              "report_date",
              "parent_version_number",
            ]
            isOneToOne: false
            referencedRelation: "reconciliation_report_versions"
            referencedColumns: [
              "id",
              "provider_account_id",
              "currency",
              "report_date",
              "version_number",
            ]
          },
        ]
      }
      reconciliation_reports: {
        Row: {
          created_at: string
          discrepancies: Json
          id: string
          report_date: string
          summary: Json
        }
        Insert: {
          created_at?: string
          discrepancies?: Json
          id?: string
          report_date: string
          summary?: Json
        }
        Update: {
          created_at?: string
          discrepancies?: Json
          id?: string
          report_date?: string
          summary?: Json
        }
        Relationships: []
      }
      refunds: {
        Row: {
          amount_ngwee: number
          breakdown: Json
          created_at: string
          id: string
          lane: number
          order_id: string
          payout_ref: string | null
          source_key: string
          status: string
          updated_at: string
        }
        Insert: {
          amount_ngwee: number
          breakdown?: Json
          created_at?: string
          id?: string
          lane: number
          order_id: string
          payout_ref?: string | null
          source_key: string
          status?: string
          updated_at?: string
        }
        Update: {
          amount_ngwee?: number
          breakdown?: Json
          created_at?: string
          id?: string
          lane?: number
          order_id?: string
          payout_ref?: string | null
          source_key?: string
          status?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "refunds_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "refunds_payout_ref_fkey"
            columns: ["payout_ref"]
            isOneToOne: false
            referencedRelation: "payouts"
            referencedColumns: ["id"]
          },
        ]
      }
      returns: {
        Row: {
          created_at: string
          evidence_paths: string[]
          fee_breakdown: Json
          id: string
          lane: number
          order_item_id: string
          status: string
          updated_at: string
        }
        Insert: {
          created_at?: string
          evidence_paths?: string[]
          fee_breakdown?: Json
          id?: string
          lane: number
          order_item_id: string
          status?: string
          updated_at?: string
        }
        Update: {
          created_at?: string
          evidence_paths?: string[]
          fee_breakdown?: Json
          id?: string
          lane?: number
          order_item_id?: string
          status?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "returns_order_item_id_fkey"
            columns: ["order_item_id"]
            isOneToOne: false
            referencedRelation: "order_items"
            referencedColumns: ["id"]
          },
        ]
      }
      review_aggregates: {
        Row: {
          entity_id: string
          entity_kind: string
          rating_bayes: number
          rating_count: number
          rating_sum: number
          updated_at: string
        }
        Insert: {
          entity_id: string
          entity_kind: string
          rating_bayes?: number
          rating_count?: number
          rating_sum?: number
          updated_at?: string
        }
        Update: {
          entity_id?: string
          entity_kind?: string
          rating_bayes?: number
          rating_count?: number
          rating_sum?: number
          updated_at?: string
        }
        Relationships: []
      }
      reviews: {
        Row: {
          body: string | null
          created_at: string
          id: string
          order_item_id: string
          photos: string[]
          rating: number
          status: string
          updated_at: string
          vendor_reply: string | null
          vendor_reply_at: string | null
        }
        Insert: {
          body?: string | null
          created_at?: string
          id?: string
          order_item_id: string
          photos?: string[]
          rating: number
          status?: string
          updated_at?: string
          vendor_reply?: string | null
          vendor_reply_at?: string | null
        }
        Update: {
          body?: string | null
          created_at?: string
          id?: string
          order_item_id?: string
          photos?: string[]
          rating?: number
          status?: string
          updated_at?: string
          vendor_reply?: string | null
          vendor_reply_at?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "reviews_order_item_id_fkey"
            columns: ["order_item_id"]
            isOneToOne: true
            referencedRelation: "order_items"
            referencedColumns: ["id"]
          },
        ]
      }
      rfq_messages: {
        Row: {
          body: string
          created_at: string
          id: string
          sender_id: string
          sender_role: string
          thread_id: string
        }
        Insert: {
          body: string
          created_at?: string
          id?: string
          sender_id: string
          sender_role: string
          thread_id: string
        }
        Update: {
          body?: string
          created_at?: string
          id?: string
          sender_id?: string
          sender_role?: string
          thread_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "rfq_messages_thread_id_fkey"
            columns: ["thread_id"]
            isOneToOne: false
            referencedRelation: "rfq_threads"
            referencedColumns: ["id"]
          },
        ]
      }
      rfq_threads: {
        Row: {
          created_at: string
          customer_id: string
          id: string
          last_message_at: string | null
          listing_id: string | null
          package_id: string | null
          package_snapshot: Json | null
          quote_price_ngwee: number | null
          quote_valid_until: string | null
          quoted_at: string | null
          requested_details: string
          service_id: string | null
          status: string
          updated_at: string
          vendor_id: string
        }
        Insert: {
          created_at?: string
          customer_id: string
          id?: string
          last_message_at?: string | null
          listing_id?: string | null
          package_id?: string | null
          package_snapshot?: Json | null
          quote_price_ngwee?: number | null
          quote_valid_until?: string | null
          quoted_at?: string | null
          requested_details: string
          service_id?: string | null
          status?: string
          updated_at?: string
          vendor_id: string
        }
        Update: {
          created_at?: string
          customer_id?: string
          id?: string
          last_message_at?: string | null
          listing_id?: string | null
          package_id?: string | null
          package_snapshot?: Json | null
          quote_price_ngwee?: number | null
          quote_valid_until?: string | null
          quoted_at?: string | null
          requested_details?: string
          service_id?: string | null
          status?: string
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "rfq_threads_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "rfq_threads_package_id_fkey"
            columns: ["package_id"]
            isOneToOne: false
            referencedRelation: "service_packages"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "rfq_threads_service_id_fkey"
            columns: ["service_id"]
            isOneToOne: false
            referencedRelation: "services"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "rfq_threads_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "rfq_threads_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      saved_searches: {
        Row: {
          alert_enabled: boolean
          alert_frequency: string
          created_at: string
          filters: Json
          id: string
          label: string | null
          last_alerted_at: string | null
          query: string
          updated_at: string
          user_id: string
        }
        Insert: {
          alert_enabled?: boolean
          alert_frequency?: string
          created_at?: string
          filters?: Json
          id?: string
          label?: string | null
          last_alerted_at?: string | null
          query?: string
          updated_at?: string
          user_id: string
        }
        Update: {
          alert_enabled?: boolean
          alert_frequency?: string
          created_at?: string
          filters?: Json
          id?: string
          label?: string | null
          last_alerted_at?: string | null
          query?: string
          updated_at?: string
          user_id?: string
        }
        Relationships: []
      }
      search_documents: {
        Row: {
          body: string
          boost_signals: Json
          category_path: string | null
          created_at: string
          embedding: string | null
          entity_id: string
          entity_kind: string
          id: string
          is_public: boolean
          lat: number | null
          lng: number | null
          locale_terms: string[] | null
          price_max_ngwee: number | null
          price_min_ngwee: number | null
          title: string
          tsv: unknown
          updated_at: string
        }
        Insert: {
          body?: string
          boost_signals?: Json
          category_path?: string | null
          created_at?: string
          embedding?: string | null
          entity_id: string
          entity_kind: string
          id?: string
          is_public?: boolean
          lat?: number | null
          lng?: number | null
          locale_terms?: string[] | null
          price_max_ngwee?: number | null
          price_min_ngwee?: number | null
          title?: string
          tsv?: unknown
          updated_at?: string
        }
        Update: {
          body?: string
          boost_signals?: Json
          category_path?: string | null
          created_at?: string
          embedding?: string | null
          entity_id?: string
          entity_kind?: string
          id?: string
          is_public?: boolean
          lat?: number | null
          lng?: number | null
          locale_terms?: string[] | null
          price_max_ngwee?: number | null
          price_min_ngwee?: number | null
          title?: string
          tsv?: unknown
          updated_at?: string
        }
        Relationships: []
      }
      search_query_log: {
        Row: {
          analytics_session_id: string | null
          created_at: string
          entity_counts: Json
          id: string
          kind: string
          normalized_term: string
          term: string
          usd_micros: number
          user_id: string | null
          zero_result: boolean
        }
        Insert: {
          analytics_session_id?: string | null
          created_at?: string
          entity_counts?: Json
          id?: string
          kind: string
          normalized_term: string
          term: string
          usd_micros?: number
          user_id?: string | null
          zero_result?: boolean
        }
        Update: {
          analytics_session_id?: string | null
          created_at?: string
          entity_counts?: Json
          id?: string
          kind?: string
          normalized_term?: string
          term?: string
          usd_micros?: number
          user_id?: string | null
          zero_result?: boolean
        }
        Relationships: []
      }
      service_categories: {
        Row: {
          archetype: string | null
          created_at: string
          icon: string | null
          image_alt: string | null
          image_public_id: string | null
          is_active: boolean
          name: string
          parent_slug: string | null
          path: string
          regulator: string | null
          show_in_customer: boolean
          show_in_vendor: boolean
          slug: string
          sort: number
          status: Database["public"]["Enums"]["taxonomy_status"]
          updated_at: string
          updated_by: string | null
        }
        Insert: {
          archetype?: string | null
          created_at?: string
          icon?: string | null
          image_alt?: string | null
          image_public_id?: string | null
          is_active?: boolean
          name: string
          parent_slug?: string | null
          path: string
          regulator?: string | null
          show_in_customer?: boolean
          show_in_vendor?: boolean
          slug: string
          sort?: number
          status?: Database["public"]["Enums"]["taxonomy_status"]
          updated_at?: string
          updated_by?: string | null
        }
        Update: {
          archetype?: string | null
          created_at?: string
          icon?: string | null
          image_alt?: string | null
          image_public_id?: string | null
          is_active?: boolean
          name?: string
          parent_slug?: string | null
          path?: string
          regulator?: string | null
          show_in_customer?: boolean
          show_in_vendor?: boolean
          slug?: string
          sort?: number
          status?: Database["public"]["Enums"]["taxonomy_status"]
          updated_at?: string
          updated_by?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "service_categories_parent_slug_fkey"
            columns: ["parent_slug"]
            isOneToOne: false
            referencedRelation: "service_categories"
            referencedColumns: ["slug"]
          },
        ]
      }
      service_free_bookings: {
        Row: {
          created_at: string
          customer_id: string
          id: string
          idempotency_key: string
          note: string | null
          preferred_date: string | null
          responded_at: string | null
          service_id: string
          status: string
          updated_at: string
          vendor_id: string
        }
        Insert: {
          created_at?: string
          customer_id: string
          id?: string
          idempotency_key: string
          note?: string | null
          preferred_date?: string | null
          responded_at?: string | null
          service_id: string
          status?: string
          updated_at?: string
          vendor_id: string
        }
        Update: {
          created_at?: string
          customer_id?: string
          id?: string
          idempotency_key?: string
          note?: string | null
          preferred_date?: string | null
          responded_at?: string | null
          service_id?: string
          status?: string
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "service_free_bookings_service_id_fkey"
            columns: ["service_id"]
            isOneToOne: false
            referencedRelation: "services"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "service_free_bookings_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "service_free_bookings_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      service_packages: {
        Row: {
          attributes: Json
          created_at: string
          delivery_days: number
          description: string | null
          id: string
          includes: string[]
          name: string
          price_ngwee: number | null
          revisions: number | null
          service_id: string
          sort_order: number
          status: string
          tier: string | null
          updated_at: string
          vendor_id: string
        }
        Insert: {
          attributes?: Json
          created_at?: string
          delivery_days: number
          description?: string | null
          id?: string
          includes?: string[]
          name: string
          price_ngwee?: number | null
          revisions?: number | null
          service_id: string
          sort_order?: number
          status?: string
          tier?: string | null
          updated_at?: string
          vendor_id: string
        }
        Update: {
          attributes?: Json
          created_at?: string
          delivery_days?: number
          description?: string | null
          id?: string
          includes?: string[]
          name?: string
          price_ngwee?: number | null
          revisions?: number | null
          service_id?: string
          sort_order?: number
          status?: string
          tier?: string | null
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "service_packages_service_id_fkey"
            columns: ["service_id"]
            isOneToOne: false
            referencedRelation: "services"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "service_packages_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "service_packages_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      service_payment_obligations: {
        Row: {
          amount_ngwee: number
          checkout_group_id: string
          created_at: string
          id: string
          job_id: string
          leg: string
          order_id: string
          work_acknowledged_at: string | null
        }
        Insert: {
          amount_ngwee: number
          checkout_group_id: string
          created_at?: string
          id?: string
          job_id: string
          leg: string
          order_id: string
          work_acknowledged_at?: string | null
        }
        Update: {
          amount_ngwee?: number
          checkout_group_id?: string
          created_at?: string
          id?: string
          job_id?: string
          leg?: string
          order_id?: string
          work_acknowledged_at?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "service_payment_obligations_checkout_group_id_fkey"
            columns: ["checkout_group_id"]
            isOneToOne: true
            referencedRelation: "checkout_groups"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "service_payment_obligations_job_id_fkey"
            columns: ["job_id"]
            isOneToOne: false
            referencedRelation: "jobs"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "service_payment_obligations_order_id_fkey"
            columns: ["order_id"]
            isOneToOne: false
            referencedRelation: "orders"
            referencedColumns: ["id"]
          },
        ]
      }
      service_reviews: {
        Row: {
          body: string | null
          created_at: string
          customer_id: string
          id: string
          job_id: string
          provider_vendor_id: string
          rating: number
          status: string
          updated_at: string
          vendor_reply: string | null
          vendor_reply_at: string | null
        }
        Insert: {
          body?: string | null
          created_at?: string
          customer_id: string
          id?: string
          job_id: string
          provider_vendor_id: string
          rating: number
          status?: string
          updated_at?: string
          vendor_reply?: string | null
          vendor_reply_at?: string | null
        }
        Update: {
          body?: string | null
          created_at?: string
          customer_id?: string
          id?: string
          job_id?: string
          provider_vendor_id?: string
          rating?: number
          status?: string
          updated_at?: string
          vendor_reply?: string | null
          vendor_reply_at?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "service_reviews_customer_id_fkey"
            columns: ["customer_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "service_reviews_job_id_fkey"
            columns: ["job_id"]
            isOneToOne: true
            referencedRelation: "jobs"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "service_reviews_provider_vendor_id_fkey"
            columns: ["provider_vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "service_reviews_provider_vendor_id_fkey"
            columns: ["provider_vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      services: {
        Row: {
          archetype: string | null
          attributes: Json
          bookable: boolean
          booking_price_ngwee: number | null
          category: string
          created_at: string
          description: string | null
          from_price_ngwee: number | null
          id: string
          includes: string[]
          is_free: boolean
          portfolio_images: string[]
          service_area: string | null
          status: string
          title: string
          updated_at: string
          vendor_id: string
        }
        Insert: {
          archetype?: string | null
          attributes?: Json
          bookable?: boolean
          booking_price_ngwee?: number | null
          category: string
          created_at?: string
          description?: string | null
          from_price_ngwee?: number | null
          id?: string
          includes?: string[]
          is_free?: boolean
          portfolio_images?: string[]
          service_area?: string | null
          status?: string
          title: string
          updated_at?: string
          vendor_id: string
        }
        Update: {
          archetype?: string | null
          attributes?: Json
          bookable?: boolean
          booking_price_ngwee?: number | null
          category?: string
          created_at?: string
          description?: string | null
          from_price_ngwee?: number | null
          id?: string
          includes?: string[]
          is_free?: boolean
          portfolio_images?: string[]
          service_area?: string | null
          status?: string
          title?: string
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "services_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "services_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      stock_claim_identities: {
        Row: {
          checkout_group_id: string
          created_at: string
          listing_id: string
          location_id: string | null
          qty: number
          remaining_stock_qty: number | null
          state: string
        }
        Insert: {
          checkout_group_id: string
          created_at?: string
          listing_id: string
          location_id?: string | null
          qty: number
          remaining_stock_qty?: number | null
          state: string
        }
        Update: {
          checkout_group_id?: string
          created_at?: string
          listing_id?: string
          location_id?: string | null
          qty?: number
          remaining_stock_qty?: number | null
          state?: string
        }
        Relationships: [
          {
            foreignKeyName: "stock_claim_identities_checkout_group_id_fkey"
            columns: ["checkout_group_id"]
            isOneToOne: false
            referencedRelation: "checkout_groups"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "stock_claim_identities_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
        ]
      }
      stock_reservations: {
        Row: {
          checkout_group_id: string
          created_at: string
          expires_at: string
          id: string
          listing_id: string
          location_id: string | null
          qty: number
          updated_at: string
        }
        Insert: {
          checkout_group_id: string
          created_at?: string
          expires_at: string
          id?: string
          listing_id: string
          location_id?: string | null
          qty: number
          updated_at?: string
        }
        Update: {
          checkout_group_id?: string
          created_at?: string
          expires_at?: string
          id?: string
          listing_id?: string
          location_id?: string | null
          qty?: number
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "stock_reservations_checkout_group_id_fkey"
            columns: ["checkout_group_id"]
            isOneToOne: false
            referencedRelation: "checkout_groups"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "stock_reservations_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "stock_reservations_location_id_fkey"
            columns: ["location_id"]
            isOneToOne: false
            referencedRelation: "vendor_locations"
            referencedColumns: ["id"]
          },
        ]
      }
      synonyms: {
        Row: {
          canonical: string
          created_at: string
          id: string
          term: string
        }
        Insert: {
          canonical: string
          created_at?: string
          id?: string
          term: string
        }
        Update: {
          canonical?: string
          created_at?: string
          id?: string
          term?: string
        }
        Relationships: []
      }
      taxonomy_slug_presentations: {
        Row: {
          banner_description_i18n: Json
          banner_public_id: string | null
          banner_title_i18n: Json
          category_slug: string
          created_at: string
          icon_public_id: string | null
          umbrella: Database["public"]["Enums"]["taxonomy_umbrella"]
          updated_at: string
          updated_by: string | null
        }
        Insert: {
          banner_description_i18n?: Json
          banner_public_id?: string | null
          banner_title_i18n?: Json
          category_slug: string
          created_at?: string
          icon_public_id?: string | null
          umbrella: Database["public"]["Enums"]["taxonomy_umbrella"]
          updated_at?: string
          updated_by?: string | null
        }
        Update: {
          banner_description_i18n?: Json
          banner_public_id?: string | null
          banner_title_i18n?: Json
          category_slug?: string
          created_at?: string
          icon_public_id?: string | null
          umbrella?: Database["public"]["Enums"]["taxonomy_umbrella"]
          updated_at?: string
          updated_by?: string | null
        }
        Relationships: []
      }
      ticket_transfers: {
        Row: {
          cancelled_at: string | null
          claimed_at: string | null
          claimed_by_user_id: string | null
          created_at: string
          expires_at: string
          from_user_id: string
          id: string
          status: string
          ticket_id: string
          to_phone: string
          updated_at: string
        }
        Insert: {
          cancelled_at?: string | null
          claimed_at?: string | null
          claimed_by_user_id?: string | null
          created_at?: string
          expires_at: string
          from_user_id: string
          id?: string
          status?: string
          ticket_id: string
          to_phone: string
          updated_at?: string
        }
        Update: {
          cancelled_at?: string | null
          claimed_at?: string | null
          claimed_by_user_id?: string | null
          created_at?: string
          expires_at?: string
          from_user_id?: string
          id?: string
          status?: string
          ticket_id?: string
          to_phone?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "ticket_transfers_ticket_id_fkey"
            columns: ["ticket_id"]
            isOneToOne: false
            referencedRelation: "tickets"
            referencedColumns: ["id"]
          },
        ]
      }
      ticket_type_instances: {
        Row: {
          allocation: number
          created_at: string
          instance_id: string
          ticket_type_id: string
          updated_at: string
        }
        Insert: {
          allocation: number
          created_at?: string
          instance_id: string
          ticket_type_id: string
          updated_at?: string
        }
        Update: {
          allocation?: number
          created_at?: string
          instance_id?: string
          ticket_type_id?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "ticket_type_instances_instance_id_fkey"
            columns: ["instance_id"]
            isOneToOne: false
            referencedRelation: "event_instances"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "ticket_type_instances_ticket_type_id_fkey"
            columns: ["ticket_type_id"]
            isOneToOne: false
            referencedRelation: "ticket_types"
            referencedColumns: ["id"]
          },
        ]
      }
      ticket_type_price_tiers: {
        Row: {
          created_at: string
          min_qty: number
          price_ngwee: number
          ticket_type_id: string
        }
        Insert: {
          created_at?: string
          min_qty: number
          price_ngwee: number
          ticket_type_id: string
        }
        Update: {
          created_at?: string
          min_qty?: number
          price_ngwee?: number
          ticket_type_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "ticket_type_price_tiers_ticket_type_id_fkey"
            columns: ["ticket_type_id"]
            isOneToOne: false
            referencedRelation: "ticket_types"
            referencedColumns: ["id"]
          },
        ]
      }
      ticket_types: {
        Row: {
          attendee_named: boolean
          created_at: string
          early_bird_price_ngwee: number | null
          early_bird_until: string | null
          event_id: string
          id: string
          kind: string
          name: string
          pass_kind: string
          per_customer_cap: number | null
          perks: string | null
          price_ngwee: number
          qty_cap: number | null
          updated_at: string
        }
        Insert: {
          attendee_named?: boolean
          created_at?: string
          early_bird_price_ngwee?: number | null
          early_bird_until?: string | null
          event_id: string
          id?: string
          kind: string
          name: string
          pass_kind?: string
          per_customer_cap?: number | null
          perks?: string | null
          price_ngwee: number
          qty_cap?: number | null
          updated_at?: string
        }
        Update: {
          attendee_named?: boolean
          created_at?: string
          early_bird_price_ngwee?: number | null
          early_bird_until?: string | null
          event_id?: string
          id?: string
          kind?: string
          name?: string
          pass_kind?: string
          per_customer_cap?: number | null
          perks?: string | null
          price_ngwee?: number
          qty_cap?: number | null
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "ticket_types_event_id_fkey"
            columns: ["event_id"]
            isOneToOne: false
            referencedRelation: "events"
            referencedColumns: ["id"]
          },
        ]
      }
      tickets: {
        Row: {
          checked_in_at: string | null
          created_at: string
          holder_name: string | null
          holder_user_id: string
          id: string
          instance_id: string
          order_item_id: string | null
          pin_hash: string | null
          qr_secret: string | null
          status: string
          ticket_type_id: string
          updated_at: string
        }
        Insert: {
          checked_in_at?: string | null
          created_at?: string
          holder_name?: string | null
          holder_user_id: string
          id?: string
          instance_id: string
          order_item_id?: string | null
          pin_hash?: string | null
          qr_secret?: string | null
          status?: string
          ticket_type_id: string
          updated_at?: string
        }
        Update: {
          checked_in_at?: string | null
          created_at?: string
          holder_name?: string | null
          holder_user_id?: string
          id?: string
          instance_id?: string
          order_item_id?: string | null
          pin_hash?: string | null
          qr_secret?: string | null
          status?: string
          ticket_type_id?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "tickets_instance_id_fkey"
            columns: ["instance_id"]
            isOneToOne: false
            referencedRelation: "event_instances"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "tickets_order_item_id_fkey"
            columns: ["order_item_id"]
            isOneToOne: false
            referencedRelation: "order_items"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "tickets_ticket_type_id_fkey"
            columns: ["ticket_type_id"]
            isOneToOne: false
            referencedRelation: "ticket_types"
            referencedColumns: ["id"]
          },
        ]
      }
      translation_overrides: {
        Row: {
          id: string
          locale: string
          message_key: string
          namespace: string
          updated_at: string
          updated_by: string | null
          value: string
        }
        Insert: {
          id?: string
          locale: string
          message_key: string
          namespace: string
          updated_at?: string
          updated_by?: string | null
          value: string
        }
        Update: {
          id?: string
          locale?: string
          message_key?: string
          namespace?: string
          updated_at?: string
          updated_by?: string | null
          value?: string
        }
        Relationships: []
      }
      user_handles: {
        Row: {
          changed_at: string
          created_at: string
          handle: string
          user_id: string
        }
        Insert: {
          changed_at?: string
          created_at?: string
          handle: string
          user_id: string
        }
        Update: {
          changed_at?: string
          created_at?: string
          handle?: string
          user_id?: string
        }
        Relationships: []
      }
      user_recently_viewed: {
        Row: {
          product_id: string
          user_id: string
          viewed_at: string
        }
        Insert: {
          product_id: string
          user_id: string
          viewed_at?: string
        }
        Update: {
          product_id?: string
          user_id?: string
          viewed_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "user_recently_viewed_product_id_fkey"
            columns: ["product_id"]
            isOneToOne: false
            referencedRelation: "products"
            referencedColumns: ["id"]
          },
        ]
      }
      user_roles: {
        Row: {
          created_at: string
          id: string
          role: string
          updated_at: string
          user_id: string
        }
        Insert: {
          created_at?: string
          id?: string
          role: string
          updated_at?: string
          user_id: string
        }
        Update: {
          created_at?: string
          id?: string
          role?: string
          updated_at?: string
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "user_roles_user_id_fkey"
            columns: ["user_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
        ]
      }
      user_saves: {
        Row: {
          created_at: string
          entity_id: string
          entity_kind: string
          user_id: string
        }
        Insert: {
          created_at?: string
          entity_id: string
          entity_kind: string
          user_id: string
        }
        Update: {
          created_at?: string
          entity_id?: string
          entity_kind?: string
          user_id?: string
        }
        Relationships: []
      }
      user_wishlist: {
        Row: {
          created_at: string
          product_id: string
          user_id: string
        }
        Insert: {
          created_at?: string
          product_id: string
          user_id: string
        }
        Update: {
          created_at?: string
          product_id?: string
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "user_wishlist_product_id_fkey"
            columns: ["product_id"]
            isOneToOne: false
            referencedRelation: "products"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_branch_events: {
        Row: {
          actor: string | null
          created_at: string
          from_status: string | null
          id: string
          note: string | null
          to_status: string
          vendor_id: string
        }
        Insert: {
          actor?: string | null
          created_at?: string
          from_status?: string | null
          id?: string
          note?: string | null
          to_status: string
          vendor_id: string
        }
        Update: {
          actor?: string | null
          created_at?: string
          from_status?: string | null
          id?: string
          note?: string | null
          to_status?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "vendor_branch_events_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "vendor_branch_events_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_branch_evidence: {
        Row: {
          content_sha256: string | null
          created_at: string
          id: string
          kind: string
          proof_type: string | null
          storage_path: string
          updated_at: string
          uploaded_by: string | null
          vendor_id: string
        }
        Insert: {
          content_sha256?: string | null
          created_at?: string
          id?: string
          kind: string
          proof_type?: string | null
          storage_path: string
          updated_at?: string
          uploaded_by?: string | null
          vendor_id: string
        }
        Update: {
          content_sha256?: string | null
          created_at?: string
          id?: string
          kind?: string
          proof_type?: string | null
          storage_path?: string
          updated_at?: string
          uploaded_by?: string | null
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "vendor_branch_evidence_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "vendor_branch_evidence_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_branch_flags: {
        Row: {
          created_at: string
          details: Json
          id: string
          kind: string
          matched_vendor_id: string | null
          resolution_note: string | null
          resolved_at: string | null
          resolved_by: string | null
          score: number
          status: string
          vendor_id: string
        }
        Insert: {
          created_at?: string
          details?: Json
          id?: string
          kind: string
          matched_vendor_id?: string | null
          resolution_note?: string | null
          resolved_at?: string | null
          resolved_by?: string | null
          score?: number
          status?: string
          vendor_id: string
        }
        Update: {
          created_at?: string
          details?: Json
          id?: string
          kind?: string
          matched_vendor_id?: string | null
          resolution_note?: string | null
          resolved_at?: string | null
          resolved_by?: string | null
          score?: number
          status?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "vendor_branch_flags_matched_vendor_id_fkey"
            columns: ["matched_vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "vendor_branch_flags_matched_vendor_id_fkey"
            columns: ["matched_vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "vendor_branch_flags_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "vendor_branch_flags_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_business_staff: {
        Row: {
          branch_ids: string[]
          business_id: string
          created_at: string
          created_by: string | null
          display_name: string
          id: string
          invite_msisdn: string | null
          role: string
          status: string
          updated_at: string
          user_id: string | null
        }
        Insert: {
          branch_ids?: string[]
          business_id: string
          created_at?: string
          created_by?: string | null
          display_name: string
          id?: string
          invite_msisdn?: string | null
          role?: string
          status?: string
          updated_at?: string
          user_id?: string | null
        }
        Update: {
          branch_ids?: string[]
          business_id?: string
          created_at?: string
          created_by?: string | null
          display_name?: string
          id?: string
          invite_msisdn?: string | null
          role?: string
          status?: string
          updated_at?: string
          user_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "vendor_business_staff_business_id_fkey"
            columns: ["business_id"]
            isOneToOne: false
            referencedRelation: "vendor_businesses"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "vendor_business_staff_user_id_fkey"
            columns: ["user_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_businesses: {
        Row: {
          created_at: string
          id: string
          legal_name: string
          owner_user_id: string
          pacra_cert_path: string | null
          pacra_number: string | null
          pacra_verified_at: string | null
          pacra_verified_by: string | null
          registration_type: string
          status: string
          tpin: string | null
          tpin_verified_at: string | null
          trial_ends_at: string
          trial_started_at: string | null
          updated_at: string
        }
        Insert: {
          created_at?: string
          id?: string
          legal_name: string
          owner_user_id: string
          pacra_cert_path?: string | null
          pacra_number?: string | null
          pacra_verified_at?: string | null
          pacra_verified_by?: string | null
          registration_type?: string
          status?: string
          tpin?: string | null
          tpin_verified_at?: string | null
          trial_ends_at?: string
          trial_started_at?: string | null
          updated_at?: string
        }
        Update: {
          created_at?: string
          id?: string
          legal_name?: string
          owner_user_id?: string
          pacra_cert_path?: string | null
          pacra_number?: string | null
          pacra_verified_at?: string | null
          pacra_verified_by?: string | null
          registration_type?: string
          status?: string
          tpin?: string | null
          tpin_verified_at?: string | null
          trial_ends_at?: string
          trial_started_at?: string | null
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "vendor_businesses_owner_user_id_fkey"
            columns: ["owner_user_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "vendor_businesses_pacra_verified_by_fkey"
            columns: ["pacra_verified_by"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_commission_overrides: {
        Row: {
          anchor: string
          created_at: string
          created_by: string
          duration_days: number | null
          ends_at: string | null
          id: string
          rate_bps: number
          reason: string
          revoked_at: string | null
          revoked_by: string | null
          starts_at: string | null
          vendor_id: string
        }
        Insert: {
          anchor?: string
          created_at?: string
          created_by: string
          duration_days?: number | null
          ends_at?: string | null
          id?: string
          rate_bps?: number
          reason: string
          revoked_at?: string | null
          revoked_by?: string | null
          starts_at?: string | null
          vendor_id: string
        }
        Update: {
          anchor?: string
          created_at?: string
          created_by?: string
          duration_days?: number | null
          ends_at?: string | null
          id?: string
          rate_bps?: number
          reason?: string
          revoked_at?: string | null
          revoked_by?: string | null
          starts_at?: string | null
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "vendor_commission_overrides_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "vendor_commission_overrides_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_extras: {
        Row: {
          active: boolean
          created_at: string
          description: string
          key: string
          name: string
          position: number
          price_is_placeholder: boolean
          price_max_ngwee: number | null
          price_ngwee: number | null
          pricing: string
          unit: string
          updated_at: string
        }
        Insert: {
          active?: boolean
          created_at?: string
          description?: string
          key: string
          name: string
          position?: number
          price_is_placeholder?: boolean
          price_max_ngwee?: number | null
          price_ngwee?: number | null
          pricing?: string
          unit?: string
          updated_at?: string
        }
        Update: {
          active?: boolean
          created_at?: string
          description?: string
          key?: string
          name?: string
          position?: number
          price_is_placeholder?: boolean
          price_max_ngwee?: number | null
          price_ngwee?: number | null
          pricing?: string
          unit?: string
          updated_at?: string
        }
        Relationships: []
      }
      vendor_extras_request_events: {
        Row: {
          actor: string | null
          actor_role: string
          created_at: string
          from_status: string | null
          id: string
          note: string | null
          quoted_price_ngwee: number | null
          request_id: string
          to_status: string
        }
        Insert: {
          actor?: string | null
          actor_role: string
          created_at?: string
          from_status?: string | null
          id?: string
          note?: string | null
          quoted_price_ngwee?: number | null
          request_id: string
          to_status: string
        }
        Update: {
          actor?: string | null
          actor_role?: string
          created_at?: string
          from_status?: string | null
          id?: string
          note?: string | null
          quoted_price_ngwee?: number | null
          request_id?: string
          to_status?: string
        }
        Relationships: [
          {
            foreignKeyName: "vendor_extras_request_events_request_id_fkey"
            columns: ["request_id"]
            isOneToOne: false
            referencedRelation: "vendor_extras_requests"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_extras_requests: {
        Row: {
          admin_note: string | null
          created_at: string
          decided_at: string | null
          extra_key: string
          id: string
          note: string | null
          quantity: number
          quoted_price_ngwee: number | null
          requested_by: string
          status: string
          updated_at: string
          vendor_id: string
        }
        Insert: {
          admin_note?: string | null
          created_at?: string
          decided_at?: string | null
          extra_key: string
          id?: string
          note?: string | null
          quantity?: number
          quoted_price_ngwee?: number | null
          requested_by: string
          status?: string
          updated_at?: string
          vendor_id: string
        }
        Update: {
          admin_note?: string | null
          created_at?: string
          decided_at?: string | null
          extra_key?: string
          id?: string
          note?: string | null
          quantity?: number
          quoted_price_ngwee?: number | null
          requested_by?: string
          status?: string
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "vendor_extras_requests_extra_key_fkey"
            columns: ["extra_key"]
            isOneToOne: false
            referencedRelation: "vendor_extras"
            referencedColumns: ["key"]
          },
          {
            foreignKeyName: "vendor_extras_requests_requested_by_fkey"
            columns: ["requested_by"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "vendor_extras_requests_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "vendor_extras_requests_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_follows: {
        Row: {
          created_at: string
          user_id: string
          vendor_id: string
        }
        Insert: {
          created_at?: string
          user_id: string
          vendor_id: string
        }
        Update: {
          created_at?: string
          user_id?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "vendor_follows_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "vendor_follows_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_licences: {
        Row: {
          created_at: string
          document_path: string | null
          expires_on: string
          expiry_date: string | null
          id: string
          issued_on: string | null
          licence_number: string
          license_body: Database["public"]["Enums"]["license_body"] | null
          regulated_class: string
          regulator: string
          reviewer_notes: string | null
          status: string
          updated_at: string
          vendor_id: string
          verified_at: string | null
          verified_by: string | null
        }
        Insert: {
          created_at?: string
          document_path?: string | null
          expires_on: string
          expiry_date?: string | null
          id?: string
          issued_on?: string | null
          licence_number: string
          license_body?: Database["public"]["Enums"]["license_body"] | null
          regulated_class: string
          regulator: string
          reviewer_notes?: string | null
          status?: string
          updated_at?: string
          vendor_id: string
          verified_at?: string | null
          verified_by?: string | null
        }
        Update: {
          created_at?: string
          document_path?: string | null
          expires_on?: string
          expiry_date?: string | null
          id?: string
          issued_on?: string | null
          licence_number?: string
          license_body?: Database["public"]["Enums"]["license_body"] | null
          regulated_class?: string
          regulator?: string
          reviewer_notes?: string | null
          status?: string
          updated_at?: string
          vendor_id?: string
          verified_at?: string | null
          verified_by?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "vendor_licences_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "vendor_licences_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_listing_variants: {
        Row: {
          compare_at_ngwee: number | null
          created_at: string
          id: string
          image_public_id: string | null
          listing_id: string
          option_value_ids: string[]
          position: number
          price_ngwee: number | null
          product_variant_id: string | null
          sku_override: string | null
          status: string
          stock_qty: number | null
          updated_at: string
        }
        Insert: {
          compare_at_ngwee?: number | null
          created_at?: string
          id?: string
          image_public_id?: string | null
          listing_id: string
          option_value_ids?: string[]
          position?: number
          price_ngwee?: number | null
          product_variant_id?: string | null
          sku_override?: string | null
          status?: string
          stock_qty?: number | null
          updated_at?: string
        }
        Update: {
          compare_at_ngwee?: number | null
          created_at?: string
          id?: string
          image_public_id?: string | null
          listing_id?: string
          option_value_ids?: string[]
          position?: number
          price_ngwee?: number | null
          product_variant_id?: string | null
          sku_override?: string | null
          status?: string
          stock_qty?: number | null
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "vendor_listing_variants_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "vendor_listing_variants_product_variant_id_fkey"
            columns: ["product_variant_id"]
            isOneToOne: false
            referencedRelation: "product_variants"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_listings: {
        Row: {
          attributes: Json
          barcode: string | null
          category_id: string | null
          compare_at_ngwee: number | null
          condition: string
          condition_detail: string
          created_at: string
          currency_code: string
          defect_notes: string | null
          description: string | null
          free_delivery: boolean
          fulfilment_mode: string
          fulfilment_options: string[]
          id: string
          imei: string | null
          lead_time_days: number | null
          made_in_zambia_claimed_at: string | null
          made_in_zambia_reference: string | null
          made_in_zambia_review_note: string | null
          made_in_zambia_reviewed_at: string | null
          made_in_zambia_reviewed_by: string | null
          made_in_zambia_status: string | null
          mileage_km: number | null
          min_steps: number
          moq: number
          price_from_ngwee: number | null
          price_ngwee: number
          price_per_base_unit_microngwee: number | null
          price_tiers: Json | null
          price_to_ngwee: number | null
          pricing_mode: string
          product_class: string
          product_id: string | null
          return_window_hours: number | null
          returnable: boolean
          sale_unit: string
          serial_number: string | null
          sku: string | null
          status: string
          stock_mode: string
          stock_qty: number | null
          title_override: string | null
          unit_step_milli: number
          updated_at: string
          vendor_capacity_per_week: number | null
          vendor_id: string
          vin: string | null
          weight_grams: number | null
          wholesale: boolean
        }
        Insert: {
          attributes?: Json
          barcode?: string | null
          category_id?: string | null
          compare_at_ngwee?: number | null
          condition: string
          condition_detail?: string
          created_at?: string
          currency_code?: string
          defect_notes?: string | null
          description?: string | null
          free_delivery?: boolean
          fulfilment_mode?: string
          fulfilment_options?: string[]
          id?: string
          imei?: string | null
          lead_time_days?: number | null
          made_in_zambia_claimed_at?: string | null
          made_in_zambia_reference?: string | null
          made_in_zambia_review_note?: string | null
          made_in_zambia_reviewed_at?: string | null
          made_in_zambia_reviewed_by?: string | null
          made_in_zambia_status?: string | null
          mileage_km?: number | null
          min_steps?: number
          moq?: number
          price_from_ngwee?: number | null
          price_ngwee: number
          price_per_base_unit_microngwee?: number | null
          price_tiers?: Json | null
          price_to_ngwee?: number | null
          pricing_mode?: string
          product_class?: string
          product_id?: string | null
          return_window_hours?: number | null
          returnable?: boolean
          sale_unit?: string
          serial_number?: string | null
          sku?: string | null
          status?: string
          stock_mode: string
          stock_qty?: number | null
          title_override?: string | null
          unit_step_milli?: number
          updated_at?: string
          vendor_capacity_per_week?: number | null
          vendor_id: string
          vin?: string | null
          weight_grams?: number | null
          wholesale?: boolean
        }
        Update: {
          attributes?: Json
          barcode?: string | null
          category_id?: string | null
          compare_at_ngwee?: number | null
          condition?: string
          condition_detail?: string
          created_at?: string
          currency_code?: string
          defect_notes?: string | null
          description?: string | null
          free_delivery?: boolean
          fulfilment_mode?: string
          fulfilment_options?: string[]
          id?: string
          imei?: string | null
          lead_time_days?: number | null
          made_in_zambia_claimed_at?: string | null
          made_in_zambia_reference?: string | null
          made_in_zambia_review_note?: string | null
          made_in_zambia_reviewed_at?: string | null
          made_in_zambia_reviewed_by?: string | null
          made_in_zambia_status?: string | null
          mileage_km?: number | null
          min_steps?: number
          moq?: number
          price_from_ngwee?: number | null
          price_ngwee?: number
          price_per_base_unit_microngwee?: number | null
          price_tiers?: Json | null
          price_to_ngwee?: number | null
          pricing_mode?: string
          product_class?: string
          product_id?: string | null
          return_window_hours?: number | null
          returnable?: boolean
          sale_unit?: string
          serial_number?: string | null
          sku?: string | null
          status?: string
          stock_mode?: string
          stock_qty?: number | null
          title_override?: string | null
          unit_step_milli?: number
          updated_at?: string
          vendor_capacity_per_week?: number | null
          vendor_id?: string
          vin?: string | null
          weight_grams?: number | null
          wholesale?: boolean
        }
        Relationships: [
          {
            foreignKeyName: "vendor_listings_category_id_fkey"
            columns: ["category_id"]
            isOneToOne: false
            referencedRelation: "categories"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "vendor_listings_product_id_fkey"
            columns: ["product_id"]
            isOneToOne: false
            referencedRelation: "products"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "vendor_listings_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "vendor_listings_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_locations: {
        Row: {
          address: string | null
          area: string | null
          city: string | null
          created_at: string
          hours: Json
          id: string
          is_primary: boolean
          label: string | null
          landmark: string
          lat: number
          lng: number
          map_url: string | null
          phone_e164: string | null
          province: string | null
          status: string
          street: string | null
          updated_at: string
          vendor_id: string
        }
        Insert: {
          address?: string | null
          area?: string | null
          city?: string | null
          created_at?: string
          hours?: Json
          id?: string
          is_primary?: boolean
          label?: string | null
          landmark: string
          lat: number
          lng: number
          map_url?: string | null
          phone_e164?: string | null
          province?: string | null
          status?: string
          street?: string | null
          updated_at?: string
          vendor_id: string
        }
        Update: {
          address?: string | null
          area?: string | null
          city?: string | null
          created_at?: string
          hours?: Json
          id?: string
          is_primary?: boolean
          label?: string | null
          landmark?: string
          lat?: number
          lng?: number
          map_url?: string | null
          phone_e164?: string | null
          province?: string | null
          status?: string
          street?: string | null
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "vendor_locations_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "vendor_locations_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_plan_assignments: {
        Row: {
          addon_price_ngwee: number | null
          assigned_at: string
          assigned_by: string | null
          billing_reference: string | null
          billing_status: string
          branch_billing_role: string
          created_at: string
          id: string
          note: string | null
          paid_through: string | null
          plan_key: string
          source: string
          updated_at: string
          vendor_id: string
        }
        Insert: {
          addon_price_ngwee?: number | null
          assigned_at?: string
          assigned_by?: string | null
          billing_reference?: string | null
          billing_status?: string
          branch_billing_role?: string
          created_at?: string
          id?: string
          note?: string | null
          paid_through?: string | null
          plan_key: string
          source?: string
          updated_at?: string
          vendor_id: string
        }
        Update: {
          addon_price_ngwee?: number | null
          assigned_at?: string
          assigned_by?: string | null
          billing_reference?: string | null
          billing_status?: string
          branch_billing_role?: string
          created_at?: string
          id?: string
          note?: string | null
          paid_through?: string | null
          plan_key?: string
          source?: string
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "vendor_plan_assignments_plan_key_fkey"
            columns: ["plan_key"]
            isOneToOne: false
            referencedRelation: "vendor_plans"
            referencedColumns: ["key"]
          },
          {
            foreignKeyName: "vendor_plan_assignments_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: true
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "vendor_plan_assignments_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: true
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_plan_overrides: {
        Row: {
          created_at: string
          created_by: string | null
          expires_at: string
          id: string
          max_images_per_listing: number | null
          max_listings: number | null
          reason: string
          unlimited_listings: boolean
          updated_at: string
          vendor_id: string
        }
        Insert: {
          created_at?: string
          created_by?: string | null
          expires_at: string
          id?: string
          max_images_per_listing?: number | null
          max_listings?: number | null
          reason: string
          unlimited_listings?: boolean
          updated_at?: string
          vendor_id: string
        }
        Update: {
          created_at?: string
          created_by?: string | null
          expires_at?: string
          id?: string
          max_images_per_listing?: number | null
          max_listings?: number | null
          reason?: string
          unlimited_listings?: boolean
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "vendor_plan_overrides_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: true
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "vendor_plan_overrides_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: true
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_plans: {
        Row: {
          active: boolean
          ad_credit_ngwee: number
          analytics_depth: string
          click_and_collect: boolean
          created_at: string
          extra_shop_price_ngwee: number | null
          featured_slots: number
          included_shops: number | null
          integrations_level: string
          is_default: boolean
          key: string
          max_images_per_listing: number
          max_listings: number | null
          multi_branch_stock: boolean
          name: string
          official_store_badge: boolean
          payout_speed: string
          position: number
          price_ngwee: number
          staff_seats: number | null
          support_level: string
          updated_at: string
          whatsapp_broadcasts_per_month: number
          wholesale_tools: boolean
        }
        Insert: {
          active?: boolean
          ad_credit_ngwee?: number
          analytics_depth?: string
          click_and_collect?: boolean
          created_at?: string
          extra_shop_price_ngwee?: number | null
          featured_slots?: number
          included_shops?: number | null
          integrations_level?: string
          is_default?: boolean
          key: string
          max_images_per_listing?: number
          max_listings?: number | null
          multi_branch_stock?: boolean
          name: string
          official_store_badge?: boolean
          payout_speed?: string
          position?: number
          price_ngwee?: number
          staff_seats?: number | null
          support_level?: string
          updated_at?: string
          whatsapp_broadcasts_per_month?: number
          wholesale_tools?: boolean
        }
        Update: {
          active?: boolean
          ad_credit_ngwee?: number
          analytics_depth?: string
          click_and_collect?: boolean
          created_at?: string
          extra_shop_price_ngwee?: number | null
          featured_slots?: number
          included_shops?: number | null
          integrations_level?: string
          is_default?: boolean
          key?: string
          max_images_per_listing?: number
          max_listings?: number | null
          multi_branch_stock?: boolean
          name?: string
          official_store_badge?: boolean
          payout_speed?: string
          position?: number
          price_ngwee?: number
          staff_seats?: number | null
          support_level?: string
          updated_at?: string
          whatsapp_broadcasts_per_month?: number
          wholesale_tools?: boolean
        }
        Relationships: []
      }
      vendor_price_change_batch_items: {
        Row: {
          actor_user_id: string | null
          batch_id: string
          created_at: string
          id: string
          listing_id: string
          new_price_ngwee: number
          old_price_ngwee: number
          title: string
          vendor_id: string
          warnings: string[]
        }
        Insert: {
          actor_user_id?: string | null
          batch_id: string
          created_at?: string
          id?: string
          listing_id: string
          new_price_ngwee: number
          old_price_ngwee: number
          title?: string
          vendor_id: string
          warnings?: string[]
        }
        Update: {
          actor_user_id?: string | null
          batch_id?: string
          created_at?: string
          id?: string
          listing_id?: string
          new_price_ngwee?: number
          old_price_ngwee?: number
          title?: string
          vendor_id?: string
          warnings?: string[]
        }
        Relationships: [
          {
            foreignKeyName: "vendor_price_change_batch_items_actor_user_id_fkey"
            columns: ["actor_user_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "vendor_price_change_batch_items_batch_id_fkey"
            columns: ["batch_id"]
            isOneToOne: false
            referencedRelation: "vendor_price_change_batches"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "vendor_price_change_batch_items_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "vendor_price_change_batch_items_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "vendor_price_change_batch_items_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_price_change_batches: {
        Row: {
          actor_user_id: string | null
          adjustment_kind: string
          adjustment_value: number
          applied_count: number
          created_at: string
          id: string
          listing_count: number
          operation_id: string
          request_hash: string
          vendor_id: string
        }
        Insert: {
          actor_user_id?: string | null
          adjustment_kind: string
          adjustment_value: number
          applied_count?: number
          created_at?: string
          id?: string
          listing_count?: number
          operation_id: string
          request_hash: string
          vendor_id: string
        }
        Update: {
          actor_user_id?: string | null
          adjustment_kind?: string
          adjustment_value?: number
          applied_count?: number
          created_at?: string
          id?: string
          listing_count?: number
          operation_id?: string
          request_hash?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "vendor_price_change_batches_actor_user_id_fkey"
            columns: ["actor_user_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "vendor_price_change_batches_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "vendor_price_change_batches_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_quotas: {
        Row: {
          created_at: string
          first_orders_cap_ngwee: number | null
          first_orders_count: number | null
          max_listings: number
          payout_velocity: Json
          tier: number
          updated_at: string
        }
        Insert: {
          created_at?: string
          first_orders_cap_ngwee?: number | null
          first_orders_count?: number | null
          max_listings: number
          payout_velocity?: Json
          tier: number
          updated_at?: string
        }
        Update: {
          created_at?: string
          first_orders_cap_ngwee?: number | null
          first_orders_count?: number | null
          max_listings?: number
          payout_velocity?: Json
          tier?: number
          updated_at?: string
        }
        Relationships: []
      }
      vendor_stock_operations: {
        Row: {
          actor_id: string
          created_at: string
          input: Json
          operation_id: string
          outcome: Json | null
          vendor_id: string
        }
        Insert: {
          actor_id: string
          created_at?: string
          input: Json
          operation_id: string
          outcome?: Json | null
          vendor_id: string
        }
        Update: {
          actor_id?: string
          created_at?: string
          input?: Json
          operation_id?: string
          outcome?: Json | null
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "vendor_stock_operations_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "vendor_stock_operations_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_storefront_collection_items: {
        Row: {
          collection_id: string
          created_at: string
          listing_id: string
          sort_order: number
        }
        Insert: {
          collection_id: string
          created_at?: string
          listing_id: string
          sort_order?: number
        }
        Update: {
          collection_id?: string
          created_at?: string
          listing_id?: string
          sort_order?: number
        }
        Relationships: [
          {
            foreignKeyName: "vendor_storefront_collection_items_collection_id_fkey"
            columns: ["collection_id"]
            isOneToOne: false
            referencedRelation: "vendor_storefront_collections"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "vendor_storefront_collection_items_listing_id_fkey"
            columns: ["listing_id"]
            isOneToOne: false
            referencedRelation: "vendor_listings"
            referencedColumns: ["id"]
          },
        ]
      }
      vendor_storefront_collections: {
        Row: {
          created_at: string
          id: string
          slug: string
          sort_order: number
          status: string
          title: string
          updated_at: string
          vendor_id: string
        }
        Insert: {
          created_at?: string
          id?: string
          slug: string
          sort_order?: number
          status?: string
          title: string
          updated_at?: string
          vendor_id: string
        }
        Update: {
          created_at?: string
          id?: string
          slug?: string
          sort_order?: number
          status?: string
          title?: string
          updated_at?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "vendor_storefront_collections_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "vendor_storefront_collections_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      vendors: {
        Row: {
          archetype: string | null
          branch_kind: string
          branch_status: string
          brand_theme: Json | null
          business_archetype: string | null
          business_id: string | null
          caps_snapshot: Json
          commercial_tier: string | null
          contact_email: string | null
          contact_phone: string | null
          cover_url: string | null
          created_at: string
          description: string | null
          display_name: string
          free_delivery_all: boolean
          free_delivery_method: string
          free_delivery_min_ngwee: number
          id: string
          is_primary_branch: boolean
          kyc_tier: number | null
          logo_url: string | null
          owner_user_id: string
          payout_hold_until: string | null
          payout_msisdn: string | null
          payout_rail: string | null
          preferred_badge: boolean
          slug: string
          status: string
          supplier_types: string[]
          updated_at: string
          whatsapp_msisdn: string | null
        }
        Insert: {
          archetype?: string | null
          branch_kind?: string
          branch_status?: string
          brand_theme?: Json | null
          business_archetype?: string | null
          business_id?: string | null
          caps_snapshot?: Json
          commercial_tier?: string | null
          contact_email?: string | null
          contact_phone?: string | null
          cover_url?: string | null
          created_at?: string
          description?: string | null
          display_name: string
          free_delivery_all?: boolean
          free_delivery_method?: string
          free_delivery_min_ngwee?: number
          id?: string
          is_primary_branch?: boolean
          kyc_tier?: number | null
          logo_url?: string | null
          owner_user_id: string
          payout_hold_until?: string | null
          payout_msisdn?: string | null
          payout_rail?: string | null
          preferred_badge?: boolean
          slug: string
          status?: string
          supplier_types?: string[]
          updated_at?: string
          whatsapp_msisdn?: string | null
        }
        Update: {
          archetype?: string | null
          branch_kind?: string
          branch_status?: string
          brand_theme?: Json | null
          business_archetype?: string | null
          business_id?: string | null
          caps_snapshot?: Json
          commercial_tier?: string | null
          contact_email?: string | null
          contact_phone?: string | null
          cover_url?: string | null
          created_at?: string
          description?: string | null
          display_name?: string
          free_delivery_all?: boolean
          free_delivery_method?: string
          free_delivery_min_ngwee?: number
          id?: string
          is_primary_branch?: boolean
          kyc_tier?: number | null
          logo_url?: string | null
          owner_user_id?: string
          payout_hold_until?: string | null
          payout_msisdn?: string | null
          payout_rail?: string | null
          preferred_badge?: boolean
          slug?: string
          status?: string
          supplier_types?: string[]
          updated_at?: string
          whatsapp_msisdn?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "vendors_business_id_fkey"
            columns: ["business_id"]
            isOneToOne: false
            referencedRelation: "vendor_businesses"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "vendors_owner_user_id_fkey"
            columns: ["owner_user_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
        ]
      }
      video_clips: {
        Row: {
          caption: string | null
          category_id: string | null
          cloudinary_public_id: string | null
          comment_count: number
          created_at: string
          duration_s: number | null
          id: string
          like_count: number
          poster_url: string | null
          published_at: string | null
          rejection_reason: string | null
          renditions: Json
          status: string
          taken_down_at: string | null
          updated_at: string
          vendor_id: string
          view_count: number
        }
        Insert: {
          caption?: string | null
          category_id?: string | null
          cloudinary_public_id?: string | null
          comment_count?: number
          created_at?: string
          duration_s?: number | null
          id?: string
          like_count?: number
          poster_url?: string | null
          published_at?: string | null
          rejection_reason?: string | null
          renditions?: Json
          status?: string
          taken_down_at?: string | null
          updated_at?: string
          vendor_id: string
          view_count?: number
        }
        Update: {
          caption?: string | null
          category_id?: string | null
          cloudinary_public_id?: string | null
          comment_count?: number
          created_at?: string
          duration_s?: number | null
          id?: string
          like_count?: number
          poster_url?: string | null
          published_at?: string | null
          rejection_reason?: string | null
          renditions?: Json
          status?: string
          taken_down_at?: string | null
          updated_at?: string
          vendor_id?: string
          view_count?: number
        }
        Relationships: [
          {
            foreignKeyName: "video_clips_category_id_fkey"
            columns: ["category_id"]
            isOneToOne: false
            referencedRelation: "categories"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "video_clips_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "video_clips_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      wa_billing_imports: {
        Row: {
          billed_usd_micro: number
          estimated_usd_micro: number
          id: string
          imported_at: string
          imported_by: string
          month_start: string
        }
        Insert: {
          billed_usd_micro: number
          estimated_usd_micro: number
          id?: string
          imported_at?: string
          imported_by: string
          month_start: string
        }
        Update: {
          billed_usd_micro?: number
          estimated_usd_micro?: number
          id?: string
          imported_at?: string
          imported_by?: string
          month_start?: string
        }
        Relationships: []
      }
      wa_confirmations: {
        Row: {
          action: string
          action_hash: string
          button_hash: string
          consumed_at: string | null
          created_at: string
          expires_at: string
          id: string
          params: Json
          persona: string
          phone: string
        }
        Insert: {
          action: string
          action_hash: string
          button_hash: string
          consumed_at?: string | null
          created_at?: string
          expires_at: string
          id?: string
          params?: Json
          persona: string
          phone: string
        }
        Update: {
          action?: string
          action_hash?: string
          button_hash?: string
          consumed_at?: string | null
          created_at?: string
          expires_at?: string
          id?: string
          params?: Json
          persona?: string
          phone?: string
        }
        Relationships: []
      }
      wa_events: {
        Row: {
          action: string | null
          entity_id: string | null
          finished_at: string | null
          id: string
          message_hash: string
          message_type: string
          outcome: string
          persona: string | null
          received_at: string
          session_id: string | null
        }
        Insert: {
          action?: string | null
          entity_id?: string | null
          finished_at?: string | null
          id?: string
          message_hash: string
          message_type?: string
          outcome?: string
          persona?: string | null
          received_at?: string
          session_id?: string | null
        }
        Update: {
          action?: string | null
          entity_id?: string | null
          finished_at?: string | null
          id?: string
          message_hash?: string
          message_type?: string
          outcome?: string
          persona?: string | null
          received_at?: string
          session_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "wa_events_session_id_fkey"
            columns: ["session_id"]
            isOneToOne: false
            referencedRelation: "wa_sessions"
            referencedColumns: ["id"]
          },
        ]
      }
      wa_handoff_replies: {
        Row: {
          author_id: string
          body: string
          created_at: string
          handoff_id: string
          id: string
        }
        Insert: {
          author_id: string
          body: string
          created_at?: string
          handoff_id: string
          id?: string
        }
        Update: {
          author_id?: string
          body?: string
          created_at?: string
          handoff_id?: string
          id?: string
        }
        Relationships: [
          {
            foreignKeyName: "wa_handoff_replies_handoff_id_fkey"
            columns: ["handoff_id"]
            isOneToOne: false
            referencedRelation: "wa_handoffs"
            referencedColumns: ["id"]
          },
        ]
      }
      wa_handoffs: {
        Row: {
          closed_at: string | null
          closed_by: string | null
          due_at: string
          first_reply_at: string | null
          id: string
          opened_at: string
          persona: string
          phone: string
          profile_id: string | null
          status: string
        }
        Insert: {
          closed_at?: string | null
          closed_by?: string | null
          due_at: string
          first_reply_at?: string | null
          id?: string
          opened_at?: string
          persona?: string
          phone: string
          profile_id?: string | null
          status?: string
        }
        Update: {
          closed_at?: string | null
          closed_by?: string | null
          due_at?: string
          first_reply_at?: string | null
          id?: string
          opened_at?: string
          persona?: string
          phone?: string
          profile_id?: string | null
          status?: string
        }
        Relationships: [
          {
            foreignKeyName: "wa_handoffs_profile_id_fkey"
            columns: ["profile_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
        ]
      }
      wa_sessions: {
        Row: {
          id: string
          last_inbound_at: string
          node: string
          persona: string | null
          phone: string
          profile_id: string | null
          started_at: string
          state: Json
          vendor_id: string | null
        }
        Insert: {
          id?: string
          last_inbound_at?: string
          node?: string
          persona?: string | null
          phone: string
          profile_id?: string | null
          started_at?: string
          state?: Json
          vendor_id?: string | null
        }
        Update: {
          id?: string
          last_inbound_at?: string
          node?: string
          persona?: string | null
          phone?: string
          profile_id?: string | null
          started_at?: string
          state?: Json
          vendor_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "wa_sessions_profile_id_fkey"
            columns: ["profile_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "wa_sessions_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "wa_sessions_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      wa_spend_alerts: {
        Row: {
          created_at: string
          kind: string
          month_start: string
        }
        Insert: {
          created_at?: string
          kind: string
          month_start: string
        }
        Update: {
          created_at?: string
          kind?: string
          month_start?: string
        }
        Relationships: []
      }
      wa_spend_ledger: {
        Row: {
          category: string
          created_at: string
          estimated_usd_micro: number
          id: string
          month_start: string
          outbox_id: string
          settled_at: string | null
          status: string
        }
        Insert: {
          category: string
          created_at?: string
          estimated_usd_micro: number
          id?: string
          month_start: string
          outbox_id: string
          settled_at?: string | null
          status?: string
        }
        Update: {
          category?: string
          created_at?: string
          estimated_usd_micro?: number
          id?: string
          month_start?: string
          outbox_id?: string
          settled_at?: string | null
          status?: string
        }
        Relationships: []
      }
      web_push_deliveries: {
        Row: {
          attempts: number
          created_at: string
          id: string
          last_error: string | null
          last_status_code: number | null
          next_attempt_at: string
          notification_id: string
          recipient_user_id: string
          sent_at: string | null
          status: string
          subscription_id: string
          updated_at: string
        }
        Insert: {
          attempts?: number
          created_at?: string
          id?: string
          last_error?: string | null
          last_status_code?: number | null
          next_attempt_at?: string
          notification_id: string
          recipient_user_id: string
          sent_at?: string | null
          status?: string
          subscription_id: string
          updated_at?: string
        }
        Update: {
          attempts?: number
          created_at?: string
          id?: string
          last_error?: string | null
          last_status_code?: number | null
          next_attempt_at?: string
          notification_id?: string
          recipient_user_id?: string
          sent_at?: string | null
          status?: string
          subscription_id?: string
          updated_at?: string
        }
        Relationships: [
          {
            foreignKeyName: "web_push_deliveries_notification_id_fkey"
            columns: ["notification_id"]
            isOneToOne: false
            referencedRelation: "in_app_notifications"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "web_push_deliveries_subscription_id_fkey"
            columns: ["subscription_id"]
            isOneToOne: false
            referencedRelation: "web_push_subscriptions"
            referencedColumns: ["id"]
          },
        ]
      }
      web_push_subscriptions: {
        Row: {
          audience: string
          auth_secret: string
          created_at: string
          endpoint: string
          id: string
          p256dh: string
          updated_at: string
          user_id: string
        }
        Insert: {
          audience: string
          auth_secret: string
          created_at?: string
          endpoint: string
          id?: string
          p256dh: string
          updated_at?: string
          user_id: string
        }
        Update: {
          audience?: string
          auth_secret?: string
          created_at?: string
          endpoint?: string
          id?: string
          p256dh?: string
          updated_at?: string
          user_id?: string
        }
        Relationships: []
      }
      webhook_events: {
        Row: {
          created_at: string
          event_id: string
          id: string
          payload_sha256: string | null
          processed_at: string | null
          provider: string
          quarantine_reason: string | null
          quarantined_at: string | null
          raw: Json
          signature_valid: boolean
          verification_version: string | null
          verified_at: string | null
        }
        Insert: {
          created_at?: string
          event_id: string
          id?: string
          payload_sha256?: string | null
          processed_at?: string | null
          provider: string
          quarantine_reason?: string | null
          quarantined_at?: string | null
          raw?: Json
          signature_valid?: boolean
          verification_version?: string | null
          verified_at?: string | null
        }
        Update: {
          created_at?: string
          event_id?: string
          id?: string
          payload_sha256?: string | null
          processed_at?: string | null
          provider?: string
          quarantine_reason?: string | null
          quarantined_at?: string | null
          raw?: Json
          signature_valid?: boolean
          verification_version?: string | null
          verified_at?: string | null
        }
        Relationships: []
      }
      whatsapp_inbound_messages: {
        Row: {
          auto_replied_at: string | null
          body: string | null
          from_phone: string
          handoff_id: string | null
          id: string
          intent: string
          message_type: string
          profile_id: string | null
          received_at: string
          resolved_at: string | null
          resolved_by: string | null
          status: string
          wa_message_id: string
        }
        Insert: {
          auto_replied_at?: string | null
          body?: string | null
          from_phone: string
          handoff_id?: string | null
          id?: string
          intent?: string
          message_type?: string
          profile_id?: string | null
          received_at?: string
          resolved_at?: string | null
          resolved_by?: string | null
          status?: string
          wa_message_id: string
        }
        Update: {
          auto_replied_at?: string | null
          body?: string | null
          from_phone?: string
          handoff_id?: string | null
          id?: string
          intent?: string
          message_type?: string
          profile_id?: string | null
          received_at?: string
          resolved_at?: string | null
          resolved_by?: string | null
          status?: string
          wa_message_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "whatsapp_inbound_messages_handoff_id_fkey"
            columns: ["handoff_id"]
            isOneToOne: false
            referencedRelation: "wa_handoffs"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "whatsapp_inbound_messages_profile_id_fkey"
            columns: ["profile_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
        ]
      }
      whatsapp_otp_attempts: {
        Row: {
          attempted_at: string
          id: number
          phone_hash: string
        }
        Insert: {
          attempted_at?: string
          id?: never
          phone_hash: string
        }
        Update: {
          attempted_at?: string
          id?: never
          phone_hash?: string
        }
        Relationships: []
      }
      whatsapp_pending_actions: {
        Row: {
          action: string
          code: string
          consumed_at: string | null
          created_at: string
          expires_at: string
          id: string
          params: Json
          phone: string
          source_message_id: string
          vendor_id: string
        }
        Insert: {
          action: string
          code: string
          consumed_at?: string | null
          created_at?: string
          expires_at: string
          id?: string
          params?: Json
          phone: string
          source_message_id: string
          vendor_id: string
        }
        Update: {
          action?: string
          code?: string
          consumed_at?: string | null
          created_at?: string
          expires_at?: string
          id?: string
          params?: Json
          phone?: string
          source_message_id?: string
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "whatsapp_pending_actions_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "whatsapp_pending_actions_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
      whatsapp_vendor_numbers: {
        Row: {
          bound_at: string
          bound_by: string
          id: string
          phone: string
          revoked_at: string | null
          revoked_reason: string | null
          vendor_id: string
        }
        Insert: {
          bound_at?: string
          bound_by: string
          id?: string
          phone: string
          revoked_at?: string | null
          revoked_reason?: string | null
          vendor_id: string
        }
        Update: {
          bound_at?: string
          bound_by?: string
          id?: string
          phone?: string
          revoked_at?: string | null
          revoked_reason?: string | null
          vendor_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "whatsapp_vendor_numbers_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "kyc_orphaned_tier_report"
            referencedColumns: ["vendor_id"]
          },
          {
            foreignKeyName: "whatsapp_vendor_numbers_vendor_id_fkey"
            columns: ["vendor_id"]
            isOneToOne: false
            referencedRelation: "vendors"
            referencedColumns: ["id"]
          },
        ]
      }
    }
    Views: {
      analytics_event_stream: {
        Row: {
          created_at: string | null
          entity_id: string | null
          entity_type: string | null
          event_type: string | null
          id: string | null
          props: Json | null
          session_id: string | null
          source: string | null
          user_id: string | null
        }
        Relationships: []
      }
      ask_usage_monthly: {
        Row: {
          answered_count: number | null
          month_key: string | null
          total_tokens: number | null
          total_usd_micros: number | null
        }
        Relationships: []
      }
      kyc_orphaned_tier_report: {
        Row: {
          approved_kyc_record_count: number | null
          display_name: string | null
          kyc_record_count: number | null
          slug: string | null
          stored_kyc_tier: number | null
          vendor_id: string | null
          vendor_status: string | null
          vendor_updated_at: string | null
        }
        Insert: {
          approved_kyc_record_count?: never
          display_name?: string | null
          kyc_record_count?: never
          slug?: string | null
          stored_kyc_tier?: number | null
          vendor_id?: string | null
          vendor_status?: string | null
          vendor_updated_at?: string | null
        }
        Update: {
          approved_kyc_record_count?: never
          display_name?: string | null
          kyc_record_count?: never
          slug?: string | null
          stored_kyc_tier?: number | null
          vendor_id?: string | null
          vendor_status?: string | null
          vendor_updated_at?: string | null
        }
        Relationships: []
      }
    }
    Functions: {
      adjust_vendor_stock: {
        Args: {
          p_actor_id: string
          p_delta: number
          p_listing_id: string
          p_location_id: string
          p_operation_id: string
          p_reason: string
          p_sale_unit: string
          p_unit_step_milli: number
          p_vendor_id: string
        }
        Returns: Json
      }
      ai_assist_add_text_spend: {
        Args: { p_cap: number; p_micros: number; p_month_key: string }
        Returns: {
          killed: boolean
          total_usd_micros: number
        }[]
      }
      ai_assist_reset_text_kill: {
        Args: { p_month_key?: string }
        Returns: boolean
      }
      analytics_commercial_daily: {
        Args: { p_from: string; p_to: string }
        Returns: {
          checkouts_started: number
          day: string
          gmv_paid_ngwee: number
          orders_cancelled: number
          orders_paid: number
          orders_placed: number
          paid_checkout_total_ngwee: number
          paid_checkouts: number
          payments_succeeded: number
          payments_succeeded_ngwee: number
        }[]
      }
      analytics_rollup_day: {
        Args: { p_day: string; p_idle_minutes?: number }
        Returns: number
      }
      analytics_search_daily_purge: {
        Args: { p_limit?: number; p_today: string }
        Returns: number
      }
      append_reconciliation_report_version: {
        Args: { p_report: Json }
        Returns: Json
      }
      apply_cart_add_idempotent: {
        Args: {
          p_body: Json
          p_cart_id: string
          p_expected_location_id: string
          p_expected_qty: number
          p_guest_token: string
          p_key: string
          p_listing_id: string
          p_location_id: string
          p_qty: number
          p_unit_price_ngwee: number
          p_user_id: string
          p_wholesale: boolean
        }
        Returns: string
      }
      apply_cart_add_idempotent_v2: {
        Args: {
          p_body: Json
          p_cart_id: string
          p_expected_location_id: string
          p_expected_qty: number
          p_guest_token: string
          p_key: string
          p_listing_id: string
          p_listing_variant_id: string
          p_location_id: string
          p_qty: number
          p_unit_price_ngwee: number
          p_user_id: string
          p_wholesale: boolean
        }
        Returns: string
      }
      apply_login_cart_merge: {
        Args: {
          p_expected_authority: Json
          p_expected_guest_items: Json
          p_expected_user_items: Json
          p_guest_cart_id: string
          p_guest_token: string
          p_merged_items: Json
          p_removed_items: Json
          p_resolution: Json
          p_user_cart_id: string
          p_user_id: string
        }
        Returns: Json
      }
      apply_prepaid_collection_success: {
        Args: {
          p_actor_id: string
          p_note: string
          p_observation: Json
          p_payment_id: string
        }
        Returns: Json
      }
      apply_vendor_bulk_price: {
        Args: {
          p_actor_user_id: string
          p_adjustment_kind: string
          p_adjustment_value: number
          p_items: Json
          p_operation_id: string
          p_request_hash: string
          p_vendor_id: string
        }
        Returns: Json
      }
      approve_kyc_vendor: {
        Args: {
          p_actor_id: string
          p_kyc_record_id: string
          p_reviewer_notes?: string
          p_tier: number
        }
        Returns: Json
      }
      ask_current_day_key: { Args: never; Returns: string }
      ask_current_month_key: { Args: never; Returns: string }
      ask_daily_limit_for_tier: { Args: { p_tier: string }; Returns: number }
      ask_daily_used: {
        Args: {
          p_client_ip: unknown
          p_day_key: string
          p_guest_key: string
          p_user_id: string
        }
        Returns: number
      }
      ask_monthly_cap_usd_micros: { Args: never; Returns: number }
      ask_quota_status: {
        Args: { p_client_ip: unknown; p_guest_key: string; p_user_id: string }
        Returns: {
          daily_limit: number
          remaining: number
          tier: string
          used: number
        }[]
      }
      ask_read_config_int: {
        Args: { p_default: number; p_key: string }
        Returns: number
      }
      ask_resolve_tier: { Args: { p_user_id: string }; Returns: string }
      block_user: {
        Args: { p_actor?: string; p_other: string }
        Returns: boolean
      }
      branch_min_sibling_distance_m: { Args: never; Returns: number }
      bump_rate_counter: {
        Args: {
          p_key: string
          p_limit: number
          p_scope: string
          p_window: string
        }
        Returns: {
          allowed: boolean
          retry_after_seconds: number
        }[]
      }
      business_owner_kyc: { Args: { p_business_id: string }; Returns: string }
      business_plan_key: { Args: { p_business_id: string }; Returns: string }
      business_shop_limit: { Args: { p_business_id: string }; Returns: number }
      business_staff_seat_limit: {
        Args: { p_business_id: string }
        Returns: number
      }
      business_trial_ends_at: { Args: { p_vendor_id: string }; Returns: string }
      cart_guest_token: { Args: never; Returns: string }
      cart_merge_authority: {
        Args: {
          p_listing_ids: string[]
          p_rfq_thread_ids: string[]
          p_user_id: string
        }
        Returns: Json
      }
      cart_scope_key: {
        Args: { p_id: string; p_scope: string }
        Returns: number
      }
      catalog_entity_set_status: {
        Args: { p_entity_id: string; p_kind: string; p_status: string }
        Returns: undefined
      }
      catalog_entity_status_for_update: {
        Args: { p_entity_id: string; p_kind: string }
        Returns: string
      }
      claim_embedding_jobs: {
        Args: { p_limit: number }
        Returns: {
          body: string
          entity_id: string
          entity_kind: string
          job_id: string
          locale_terms: string[]
          search_document_id: string
          title: string
        }[]
      }
      claim_payable_payment: {
        Args: {
          p_actor_id: string
          p_checkout_id: string
          p_payment_id: string
          p_rail: string
          p_raw: Json
          p_reference: string
          p_resume?: boolean
        }
        Returns: Json
      }
      claim_stock_reservation: {
        Args: {
          p_checkout_group_id: string
          p_expires_at: string
          p_listing_id: string
          p_location_id: string
          p_qty: number
        }
        Returns: number
      }
      cleanup_expired_rate_counters: { Args: never; Returns: number }
      clip_bump_counter: {
        Args: { p_clip_id: string; p_column: string; p_delta: number }
        Returns: number
      }
      clip_record_spend: {
        Args: {
          p_bytes: number
          p_cap_usd_micros: number
          p_clips: number
          p_month_key: string
          p_usd_micros: number
        }
        Returns: number
      }
      clip_vendor_in_pilot: { Args: { p_vendor_id: string }; Returns: boolean }
      confirm_funded_service: {
        Args: { p_actor_id: string; p_job_id: string; p_system?: boolean }
        Returns: Json
      }
      consume_listing_variant_stock: {
        Args: { p_qty: number; p_variant_id: string }
        Returns: undefined
      }
      coupon_redemption_transition: {
        Args: {
          p_actor: string
          p_reason: string
          p_redemption_id: string
          p_to: string
        }
        Returns: boolean
      }
      create_service_payment_obligations: {
        Args: {
          p_customer_id: string
          p_deposit: number
          p_job_id: string
          p_order_id: string
          p_total: number
        }
        Returns: undefined
      }
      create_vendor_branch: {
        Args: { p_business_id: string; p_owner: string; p_payload: Json }
        Returns: Json
      }
      custom_access_token_hook: { Args: { event: Json }; Returns: Json }
      deactivate_admin_account: {
        Args: {
          p_actor: string
          p_reason: string
          p_request_id?: string
          p_target: string
        }
        Returns: Json
      }
      discover_by_phone_hashes: {
        Args: { p_actor: string; p_hashes: string[] }
        Returns: {
          display_name: string
          handle: string
          user_id: string
        }[]
      }
      embedding_enqueue_document: {
        Args: {
          p_entity_id: string
          p_entity_kind: string
          p_search_document_id: string
        }
        Returns: undefined
      }
      ensure_account_cart: { Args: { p_user_id: string }; Returns: string }
      ensure_vendor_ledger_accounts: {
        Args: { p_vendor_id: string }
        Returns: number
      }
      event_collab_record_create: {
        Args: { p_actor_user_id: string; p_request_id: string }
        Returns: undefined
      }
      event_collab_transition: {
        Args: {
          p_action: string
          p_actor_user_id: string
          p_event_slug?: string
          p_reason?: string
          p_request_id: string
        }
        Returns: {
          checklist: Json
          created_at: string
          decided_at: string | null
          event_draft: Json
          event_id: string | null
          id: string
          organiser_note: string | null
          organiser_vendor_id: string
          proposer_vendor_id: string
          published_at: string | null
          readiness_pct: number
          revenue_share_bps: number | null
          status: string
          submitted_at: string | null
          updated_at: string
        }
        SetofOptions: {
          from: "*"
          to: "event_collab_requests"
          isOneToOne: true
          isSetofReturn: false
        }
      }
      expand_search_terms: { Args: { p_query: string }; Returns: string }
      expire_checkout_group_if_unpaid: {
        Args: { p_checkout_id: string; p_terminal_status: string }
        Returns: boolean
      }
      expire_contact_requests: { Args: never; Returns: number }
      finalize_ask_answer: {
        Args: {
          p_model: string
          p_reservation_id: string
          p_tokens: number
          p_usd_micros: number
        }
        Returns: {
          killed: boolean
          month_total_usd_micros: number
          success: boolean
        }[]
      }
      flag_qa_item: {
        Args: {
          p_hide_at: number
          p_item_id: string
          p_kind: string
          p_user_id: string
        }
        Returns: boolean
      }
      geo_distance_m: {
        Args: { p_lat1: number; p_lat2: number; p_lng1: number; p_lng2: number }
        Returns: number
      }
      has_admin_permission: {
        Args: { p_permission: string; p_user: string }
        Returns: boolean
      }
      has_delivery_partner_consent: {
        Args: { p_user: string }
        Returns: boolean
      }
      has_role: { Args: { required_role: string }; Returns: boolean }
      insert_intake_class_a_listing: {
        Args: {
          p_expected_category_id: string
          p_listing_payload: Json
          p_product_id: string
          p_vendor_id: string
        }
        Returns: {
          id: string
          product_id: string
          status: string
        }[]
      }
      is_valid_category_copy: {
        Args: { copy: Json; max_len: number }
        Returns: boolean
      }
      is_valid_price_tiers: { Args: { tiers: Json }; Returns: boolean }
      issue_birthday_greeting: {
        Args: {
          p_code: string
          p_min_spend_ngwee: number
          p_today: string
          p_user_id: string
          p_valid_days: number
          p_value_ngwee: number
          p_year: number
        }
        Returns: string
      }
      listing_line_total_ngwee: {
        Args: { p_price_per_step_ngwee: number; p_steps: number }
        Returns: number
      }
      lock_payment_checkout_scope: {
        Args: { p_checkout: string }
        Returns: undefined
      }
      lookup_handle_card: {
        Args: { p_actor?: string; p_handle: string }
        Returns: {
          display_name: string
          handle: string
          is_contact: boolean
          user_id: string
        }[]
      }
      manage_admin_role: {
        Args: {
          p_action: string
          p_actor: string
          p_key: string
          p_name?: string
          p_permissions?: string[]
          p_target?: string
        }
        Returns: Json
      }
      moderate_catalog_entity: {
        Args: {
          p_action: string
          p_actor: string
          p_entity_id: string
          p_kind: string
          p_reason: string
        }
        Returns: {
          action: string
          actor: string | null
          created_at: string
          entity_id: string
          entity_kind: string
          from_status: string
          id: string
          reason: string
          release_reason: string | null
          released_at: string | null
          released_by: string | null
          updated_at: string
        }
        SetofOptions: {
          from: "*"
          to: "catalog_moderation_holds"
          isOneToOne: true
          isSetofReturn: false
        }
      }
      multi_branch_enabled: { Args: never; Returns: boolean }
      my_contact_requests: {
        Args: { p_actor?: string }
        Returns: {
          created_at: string
          from_user: string
          id: string
          note: string
          outgoing: boolean
          status: string
          to_user: string
        }[]
      }
      next_invoice_no: { Args: { p_series: string }; Returns: number }
      normalize_zm_msisdn: { Args: { p_raw: string }; Returns: string }
      offer_guarded_write: {
        Args: {
          p_enforce: boolean
          p_items: Json
          p_offer_id: string
          p_patch: Json
          p_vendor_id: string
        }
        Returns: number
      }
      offer_open_service_bookings: {
        Args: { p_offer_id: string }
        Returns: {
          order_id: string
          order_item_id: string
          order_status: string
          paid: boolean
        }[]
      }
      order_has_collected_money: { Args: { p_order: string }; Returns: boolean }
      order_payment_checkouts: {
        Args: { p_order: string }
        Returns: {
          checkout_group_id: string
        }[]
      }
      points_liability: { Args: never; Returns: Json }
      points_summary: { Args: { p_user: string }; Returns: Json }
      product_class_customer_released: {
        Args: { p_class: string }
        Returns: boolean
      }
      recompute_all_review_aggregates: { Args: never; Returns: number }
      recompute_review_aggregate: {
        Args: { p_entity_id: string; p_entity_kind: string }
        Returns: undefined
      }
      recompute_review_aggregate_for_order_item: {
        Args: { p_order_item_id: string }
        Returns: undefined
      }
      record_ad_placement_events: {
        Args: {
          p_clicks: number
          p_day: string
          p_impressions: number
          p_placement_id: string
        }
        Returns: number
      }
      record_collection_failure: {
        Args: { p_observation: Json; p_payment_id: string }
        Returns: undefined
      }
      record_listing_view: {
        Args: {
          p_day: string
          p_listing_id: string
          p_session_id: string
          p_surface?: string
          p_view_kind: string
          p_viewer_user_id?: string
        }
        Returns: number
      }
      redeem_beta_invite: {
        Args: { p_code: string }
        Returns: {
          outcome: string
          remaining: number
        }[]
      }
      release_ask_reservation: {
        Args: { p_reservation_id: string }
        Returns: boolean
      }
      release_catalog_moderation: {
        Args: {
          p_actor: string
          p_entity_id: string
          p_kind: string
          p_reason: string
        }
        Returns: {
          action: string
          actor: string | null
          created_at: string
          entity_id: string
          entity_kind: string
          from_status: string
          id: string
          reason: string
          release_reason: string | null
          released_at: string | null
          released_by: string | null
          updated_at: string
        }
        SetofOptions: {
          from: "*"
          to: "catalog_moderation_holds"
          isOneToOne: true
          isSetofReturn: false
        }
      }
      release_offer_gift_reservations: {
        Args: {
          p_action: string
          p_after: Json
          p_before: Json
          p_order_id: string
        }
        Returns: undefined
      }
      remove_contact: {
        Args: { p_actor?: string; p_other: string }
        Returns: boolean
      }
      reserve_ask_quota: {
        Args: {
          p_client_ip: unknown
          p_guest_key: string
          p_question_hash: string
          p_user_id: string
        }
        Returns: {
          allowed: boolean
          reason: string
          reservation_id: string
        }[]
      }
      reserve_ask_quota_daily: {
        Args: {
          p_client_ip: unknown
          p_guest_key: string
          p_question_hash: string
          p_user_id: string
        }
        Returns: {
          allowed: boolean
          daily_limit: number
          reason: string
          remaining: number
          reservation_id: string
          tier: string
          used: number
        }[]
      }
      reserve_coupon_redemption: {
        Args: {
          p_checkout_group_id: string
          p_coupon_id: string
          p_discount_ngwee: number
          p_user_id: string
        }
        Returns: string
      }
      reset_ask_kill_switch: {
        Args: { p_month_key?: string }
        Returns: boolean
      }
      reset_clip_kill_switch: {
        Args: { p_month_key: string }
        Returns: boolean
      }
      respond_contact_request: {
        Args: { p_action: string; p_actor?: string; p_request_id: string }
        Returns: {
          request_id: string
          status: string
          thread_id: string
        }[]
      }
      review_bayes_value: {
        Args: { p_rating_count: number; p_rating_sum: number }
        Returns: number
      }
      review_pending_product_question: {
        Args: {
          p_action: string
          p_actor: string
          p_actor_roles: string[]
          p_question_id: string
          p_to_status: string
        }
        Returns: boolean
      }
      search_apply_boost: {
        Args: { p_base_score: number; p_boost_signals: Json }
        Returns: number
      }
      search_cascade_vendor_children: {
        Args: { p_vendor_id: string }
        Returns: undefined
      }
      search_document_tsv: {
        Args: { p_body: string; p_locale_terms: string[]; p_title: string }
        Returns: unknown
      }
      search_mark_unpublished: {
        Args: { p_entity_id: string; p_entity_kind: string }
        Returns: undefined
      }
      search_query_facets: {
        Args: { filters?: Json; query: string; query_embedding?: string }
        Returns: Json
      }
      search_remove_document: {
        Args: { p_entity_id: string; p_entity_kind: string }
        Returns: undefined
      }
      search_rrf: {
        Args: { filters?: Json; query: string; query_embedding?: string }
        Returns: {
          body: string
          boost_signals: Json
          category_path: string
          entity_id: string
          entity_kind: string
          id: string
          lat: number
          lng: number
          locale_terms: string[]
          price_max_ngwee: number
          price_min_ngwee: number
          rrf_score: number
          title: string
        }[]
      }
      search_upsert_event: { Args: { p_event_id: string }; Returns: undefined }
      search_upsert_listing: {
        Args: { p_listing_id: string }
        Returns: undefined
      }
      search_upsert_product: {
        Args: { p_product_id: string }
        Returns: undefined
      }
      search_upsert_service: {
        Args: { p_service_id: string }
        Returns: undefined
      }
      search_upsert_vendor: {
        Args: { p_vendor_id: string }
        Returns: undefined
      }
      send_chat_message: {
        Args: {
          p_actor?: string
          p_body?: string
          p_card?: Json
          p_kind: string
          p_thread_id: string
        }
        Returns: {
          created_at: string
          message_id: string
        }[]
      }
      send_contact_request: {
        Args: { p_actor?: string; p_note?: string; p_to_handle: string }
        Returns: {
          request_id: string
          status: string
        }[]
      }
      service_buyer_acknowledged: {
        Args: { p_job_id: string }
        Returns: boolean
      }
      service_obligation_is_valid: {
        Args: { p_obligation: string }
        Returns: boolean
      }
      set_my_handle: {
        Args: { p_actor?: string; p_handle: string }
        Returns: string
      }
      set_phone_discovery: {
        Args: { p_enabled: boolean; p_phone_hash: string; p_user: string }
        Returns: boolean
      }
      stranded_bundle_service_bookings: {
        Args: never
        Returns: {
          offer_id: string
          open_bookings: number
          reason: string
          vendor_id: string
        }[]
      }
      transition_ad_placement: {
        Args: {
          p_actor: string
          p_placement_id: string
          p_reason?: string
          p_to_status: string
        }
        Returns: {
          advertiser_kind: string
          advertiser_name: string
          advertiser_vendor_id: string | null
          body: string | null
          created_at: string
          created_by: string | null
          cta_href: string
          cta_label: string | null
          enabled: boolean
          ends_at: string
          headline: string
          id: string
          image_public_id: string
          paid_amount_ngwee: number
          payment_reference: string | null
          placement_type: string
          priority: number
          starts_at: string
          status: string
          target_id: string | null
          target_kind: string | null
          updated_at: string
          updated_by: string | null
        }
        SetofOptions: {
          from: "*"
          to: "ad_placements"
          isOneToOne: true
          isSetofReturn: false
        }
      }
      transition_service_free_booking: {
        Args: { p_actor: string; p_booking_id: string; p_to: string }
        Returns: string
      }
      transition_vendor_branch: {
        Args: {
          p_actor: string
          p_note?: string
          p_to: string
          p_vendor_id: string
        }
        Returns: Json
      }
      transition_vendor_extras_request: {
        Args: {
          p_actor: string
          p_actor_role: string
          p_note?: string
          p_quoted_price_ngwee?: number
          p_request_id: string
          p_to: string
        }
        Returns: Json
      }
      transition_vendor_suspend: {
        Args: {
          p_actor: string
          p_details?: Json
          p_reason: string
          p_vendor_id: string
        }
        Returns: string
      }
      unblock_user: {
        Args: { p_actor?: string; p_other: string }
        Returns: boolean
      }
      vendor_branch_dedup_scan: {
        Args: { p_vendor_id: string }
        Returns: number
      }
      vendor_follower_count: { Args: { p_vendor_id: string }; Returns: number }
      vendor_licence_is_valid: {
        Args: { p_class: string; p_vendor_id: string }
        Returns: boolean
      }
      vendor_plan_fee_accrues: {
        Args: { p_at?: string; p_vendor_id: string }
        Returns: boolean
      }
      vendor_plan_listing_cap: {
        Args: { p_vendor_id: string }
        Returns: number
      }
      vendor_replace_listing_variants: {
        Args: { p_groups: Json; p_listing_id: string; p_variants: Json }
        Returns: Json
      }
      wa_config_bigint: {
        Args: { p_default: number; p_name: string }
        Returns: number
      }
      wa_engine_purge: { Args: { p_now?: string }; Returns: Json }
      wa_open_event: {
        Args: {
          p_message_hash: string
          p_message_type: string
          p_phone: string
          p_sent_at: string
        }
        Returns: Json
      }
      wa_open_handoff: {
        Args: {
          p_due_at: string
          p_persona: string
          p_phone: string
          p_profile_id: string
        }
        Returns: Json
      }
      wa_reserve_spend: {
        Args: {
          p_category: string
          p_essential: boolean
          p_now?: string
          p_outbox_id: string
        }
        Returns: Json
      }
      wa_settle_spend: {
        Args: { p_delivered: boolean; p_outbox_id: string }
        Returns: boolean
      }
      whatsapp_otp_try_acquire: {
        Args: {
          p_daily_cap: number
          p_per_number: number
          p_phone_hash: string
          p_window_seconds: number
        }
        Returns: string
      }
    }
    Enums: {
      license_body:
        | "PACRA"
        | "ZAMRA"
        | "HPCZ"
        | "ZIEA"
        | "RTSA"
        | "ZEMA"
        | "ERB"
        | "WARMA"
        | "TCZ"
        | "OTHER"
      taxonomy_status: "draft" | "published" | "blocked"
      taxonomy_umbrella: "product" | "service" | "event" | "wholesale"
    }
    CompositeTypes: {
      [_ in never]: never
    }
  }
}

type DatabaseWithoutInternals = Omit<Database, "__InternalSupabase">

type DefaultSchema = DatabaseWithoutInternals[Extract<keyof Database, "public">]

export type Tables<
  DefaultSchemaTableNameOrOptions extends
    | keyof (DefaultSchema["Tables"] & DefaultSchema["Views"])
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
        DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])
    : never = never,
> = DefaultSchemaTableNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
      DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])[TableName] extends {
      Row: infer R
    }
    ? R
    : never
  : DefaultSchemaTableNameOrOptions extends keyof (DefaultSchema["Tables"] &
        DefaultSchema["Views"])
    ? (DefaultSchema["Tables"] &
        DefaultSchema["Views"])[DefaultSchemaTableNameOrOptions] extends {
        Row: infer R
      }
      ? R
      : never
    : never

export type TablesInsert<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never = never,
> = DefaultSchemaTableNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Insert: infer I
    }
    ? I
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
    ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
        Insert: infer I
      }
      ? I
      : never
    : never

export type TablesUpdate<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never = never,
> = DefaultSchemaTableNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Update: infer U
    }
    ? U
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
    ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
        Update: infer U
      }
      ? U
      : never
    : never

export type Enums<
  DefaultSchemaEnumNameOrOptions extends
    | keyof DefaultSchema["Enums"]
    | { schema: keyof DatabaseWithoutInternals },
  EnumName extends DefaultSchemaEnumNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"]
    : never = never,
> = DefaultSchemaEnumNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"][EnumName]
  : DefaultSchemaEnumNameOrOptions extends keyof DefaultSchema["Enums"]
    ? DefaultSchema["Enums"][DefaultSchemaEnumNameOrOptions]
    : never

export type CompositeTypes<
  PublicCompositeTypeNameOrOptions extends
    | keyof DefaultSchema["CompositeTypes"]
    | { schema: keyof DatabaseWithoutInternals },
  CompositeTypeName extends PublicCompositeTypeNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"]
    : never = never,
> = PublicCompositeTypeNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"][CompositeTypeName]
  : PublicCompositeTypeNameOrOptions extends keyof DefaultSchema["CompositeTypes"]
    ? DefaultSchema["CompositeTypes"][PublicCompositeTypeNameOrOptions]
    : never

export const Constants = {
  graphql_public: {
    Enums: {},
  },
  public: {
    Enums: {
      license_body: [
        "PACRA",
        "ZAMRA",
        "HPCZ",
        "ZIEA",
        "RTSA",
        "ZEMA",
        "ERB",
        "WARMA",
        "TCZ",
        "OTHER",
      ],
      taxonomy_status: ["draft", "published", "blocked"],
      taxonomy_umbrella: ["product", "service", "event", "wholesale"],
    },
  },
} as const

