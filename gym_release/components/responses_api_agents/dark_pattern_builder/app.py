from gym_release.product_agent import ProductBuilder
from nemo_gym.utils import is_nemo_gym_fastapi_entrypoint

if __name__ == "__main__" or is_nemo_gym_fastapi_entrypoint(__file__):
    app = ProductBuilder.run_webserver()
