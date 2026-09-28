// Adapted by UniBPM from Keycloak extension 7.24.0: Spring 7 APIs and source formatting.

package org.camunda.bpm.extension.keycloak.cache;

import java.util.function.Function;

/** A no-op implementation of the QueryCache. */
public class PassThroughCache<K, V> implements QueryCache<K, V> {

  /** {@inheritDoc} */
  @Override
  public V getOrCompute(K key, Function<K, V> computation) {
    return computation.apply(key);
  }

  /** {@inheritDoc} */
  @Override
  public void clear() {
    // no-op
  }
}
