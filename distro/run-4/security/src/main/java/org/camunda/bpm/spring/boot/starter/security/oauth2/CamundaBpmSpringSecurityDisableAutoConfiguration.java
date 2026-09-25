/*
 * Copyright Camunda Services GmbH and/or licensed to Camunda Services GmbH
 * under one or more contributor license agreements. See the NOTICE file
 * distributed with this work for additional information regarding copyright
 * ownership. Camunda licenses this file to you under the Apache License,
 * Version 2.0; you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

package org.camunda.bpm.spring.boot.starter.security.oauth2;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.AutoConfiguration;
import org.springframework.boot.autoconfigure.condition.ConditionalOnMissingBean;
import org.springframework.boot.security.autoconfigure.web.servlet.ServletWebSecurityAutoConfiguration;
import org.springframework.boot.security.oauth2.client.autoconfigure.OAuth2ClientAutoConfiguration;
import org.springframework.boot.security.oauth2.client.autoconfigure.servlet.OAuth2ClientWebSecurityAutoConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.oauth2.client.registration.ClientRegistrationRepository;
import org.springframework.security.web.SecurityFilterChain;

/** Leaves authentication to Run when neither OAuth2 nor a project chain is configured. */
@AutoConfiguration(
    after = {OAuth2ClientAutoConfiguration.class,
        CamundaSpringSecurityOAuth2AutoConfiguration.class},
    before = {OAuth2ClientWebSecurityAutoConfiguration.class,
        ServletWebSecurityAutoConfiguration.class})
@ConditionalOnMissingBean({ClientRegistrationRepository.class, SecurityFilterChain.class})
public class CamundaBpmSpringSecurityDisableAutoConfiguration {

  private static final Logger logger =
      LoggerFactory.getLogger(CamundaBpmSpringSecurityDisableAutoConfiguration.class);

  /** Preserves Run's own Webapp and REST authentication when OAuth2 is not configured. */
  @Bean
  public SecurityFilterChain filterChainPermitAll(HttpSecurity http) throws Exception {
    logger.info("Disabling Camunda Spring Security oauth2 integration");
    http.authorizeHttpRequests(customizer -> customizer.anyRequest().permitAll())
        .cors(AbstractHttpConfigurer::disable)
        .csrf(AbstractHttpConfigurer::disable);
    return http.build();
  }
}
